"""Pure analysis helpers: linear regression and temperature-stability assessment.

No Qt, no I/O — unit-testable. The UI passes plain numbers in and renders the
returned result types; all policy (thresholds, staleness window) stays in the UI.
"""

import statistics
import warnings
from enum import Enum
from typing import List, NamedTuple, Optional, Sequence, Tuple

from numpy import linspace, exp, asarray, isfinite, inf
from scipy.optimize import curve_fit, OptimizeWarning

def slice_by_time(times: Sequence[float], temps: Sequence[float],
                  t0: float, t1: float) -> Tuple[List[float], List[float]]:
    """Return the (times, temps) whose timestamp falls within [t0, t1]."""
    xs: List[float] = []
    ys: List[float] = []
    for t, v in zip(times, temps):
        if t0 <= t <= t1:
            xs.append(t)
            ys.append(v)
    return xs, ys


class ProbeStats(NamedTuple):
    n: int
    mean: Optional[float] = None
    std: Optional[float] = None    # sample stdev; 0.0 for a single point
    minimum: Optional[float] = None
    maximum: Optional[float] = None


def probe_stats(times: Sequence[float], temps: Sequence[float],
                t0: float, t1: float) -> ProbeStats:
    """Summary statistics for one probe over the time window [t0, t1]."""
    _, ys = slice_by_time(times, temps, t0, t1)
    n = len(ys)
    if n == 0:
        return ProbeStats(0)
    std = statistics.stdev(ys) if n >= 2 else 0.0
    return ProbeStats(n, sum(ys) / n, std, min(ys), max(ys))


def linreg(xs: Sequence[float], ys: Sequence[float]) -> Tuple[Optional[float], Optional[float]]:
    """Ordinary least-squares. Returns ``(slope, intercept)``, or ``(None, None)``
    if the fit is degenerate (no spread in x / insufficient points)."""
    n = len(xs)
    sx  = sum(xs);  sy  = sum(ys)
    sxx = sum(x * x for x in xs)
    sxy = sum(x * y for x, y in zip(xs, ys))
    denom = n * sxx - sx * sx
    if denom == 0:
        return None, None
    slope = (n * sxy - sx * sy) / denom
    intercept = (sy - slope * sx) / n
    return slope, intercept


def linear_fit_series(xs: Sequence[float], ys: Sequence[float],
                      t0: float, t1: float) -> Optional[dict]:
    """OLS fit over [t0, t1]. Returns the two-point line series plus ``slope``
    (°C/s), or ``None`` if the fit is degenerate."""
    slope, intercept = linreg(xs, ys)
    if slope is None:
        return None
    return {"x": [t0, t1],
            "y": [intercept + slope * t0, intercept + slope * t1],
            "slope": slope}


def exp_fit_series(xs: Sequence[float], ys: Sequence[float],
                   t0: float, t1: float, n: int = 100) -> dict:
    """Fit T = T_sat − A·exp(−t / t_change) over [t0, t1]. Returns a sampled curve
    series, the ``T_sat`` and ``t_change`` params, and a ``reliable`` flag. Raises
    on a failed fit.

    ``reliable`` is False when the parameter covariance is not finite — scipy's
    signal that the model is underdetermined (too few points / too little
    curvature), so the returned params are essentially unconstrained.

    Robustness measures:
    - xs are shifted to [0, span] before fitting to avoid numerical blow-up when
      the measurement window starts late in the session (e.g. t₀ = 300 s).
    - t_change is bounded to (0, 10·span]: prevents the degenerate t_change → ∞
      solution (exponential collapses into a line) and switches scipy to the
      more stable Trust Region Reflective solver.
    """
    model = lambda t, T_sat, A, t_change: T_sat - A * exp(-t / t_change)
    span = (t1 - t0) or 1.0
    xs_s = asarray(xs, float) - t0          # shift to [0, span]
    ys_a = asarray(ys, float)
    p0     = (ys_a[-1], ys_a[-1] - ys_a[0], span / 3)
    bounds = ([-inf, -inf, 1e-3], [inf, inf, span * 10])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OptimizeWarning)
        params, pcov = curve_fit(model, xs_s, ys_a, p0=p0,
                                 bounds=bounds, maxfev=5000)
    xf = linspace(0, span, n)
    return {"x": (xf + t0).tolist(), "y": model(xf, *params).tolist(),
            "T_sat": params[0], "t_change": params[2], "SAR": params[1]/params[2],  # initial slope at t=0, °C/s
            "reliable": bool(isfinite(pcov).all())}


class ProbeStatus(Enum):
    NO_DATA = "no_data"
    STALE = "stale"
    COLLECTING = "collecting"
    STABLE = "stable"
    UNSTABLE = "unstable"


class ProbeStability(NamedTuple):
    status: ProbeStatus
    std: Optional[float] = None    # °C, set for STABLE / UNSTABLE
    age: Optional[float] = None    # seconds since the probe's last sample


class StabilityReport(NamedTuple):
    probes: List[ProbeStability]   # one entry per probe, in order
    overall: Optional[bool]        # True=all assessed stable, False=any unstable, None=undetermined


def assess_probe(times: Sequence[float], temps: Sequence[float], now_rel: float,
                 window: float, threshold: float, stale_after: float) -> ProbeStability:
    """Assess one probe's stability over the last ``window`` seconds up to
    ``now_rel`` (relative seconds). ``stale_after`` is the max age before the
    probe is considered to have stopped reporting."""
    if not times:
        return ProbeStability(ProbeStatus.NO_DATA)
    age = now_rel - times[-1]
    if age > stale_after:
        return ProbeStability(ProbeStatus.STALE, age=age)
    cutoff = now_rel - window
    # Do not assess stability until we have at least one sample older than the
    # window start; this prevents early "stable" status right after connect.
    has_pre_window_sample = any(t < cutoff for t in times)
    if not has_pre_window_sample:
        return ProbeStability(ProbeStatus.COLLECTING, age=age)
    win_temps = [v for t, v in zip(times, temps) if t >= cutoff]
    if len(win_temps) < 2:
        return ProbeStability(ProbeStatus.COLLECTING, age=age)
    std = statistics.stdev(win_temps)
    if std <= threshold:
        return ProbeStability(ProbeStatus.STABLE, std=std, age=age)
    return ProbeStability(ProbeStatus.UNSTABLE, std=std, age=age)


def compute_stability(times_per_probe: Sequence[Sequence[float]],
                      temps_per_probe: Sequence[Sequence[float]],
                      now_rel: float, window: float, threshold: float,
                      stale_after: float) -> StabilityReport:
    """Assess every probe and summarise. Overall is True only if at least one
    probe could be assessed and none of the assessed probes are unstable."""
    probes = [assess_probe(t, v, now_rel, window, threshold, stale_after)
              for t, v in zip(times_per_probe, temps_per_probe)]
    assessed = [p for p in probes
                if p.status in (ProbeStatus.STABLE, ProbeStatus.UNSTABLE)]
    if not assessed:
        overall: Optional[bool] = None
    elif any(p.status is ProbeStatus.UNSTABLE for p in assessed):
        overall = False
    else:
        overall = True
    return StabilityReport(probes, overall)
