# 006: Pre-commit hook running the check

Category: enhancement
Status: ready-for-agent
Effort: dev-env
Blocked by: 005

**What to build:** a commit is refused when the check from
[Check script and first tests](005-check-script-and-first-tests.md) fails, so
the repo has a guardrail instead of relying on whoever commits to remember.
The hook is committed with the repo and enabled with one documented setup
step (README build/dev setup section).

- [ ] Committing with a failing test or a broken import is refused
- [ ] Committing a clean tree succeeds
- [ ] The hook lives in the repo and the one-time setup step is documented

## Comments
