# 008: Quiet build log

Category: enhancement
Status: ready-for-agent
Effort: dev-env
Blocked by: None (can start immediately)

**What to build:** the build script's output shows only PyInstaller warnings
and errors plus its own lines (version, built path/size, deploy result),
instead of hundreds of INFO lines. A failing build still shows why.

- [ ] A successful build prints a short log ending with the version and "Built:" lines
- [ ] A failing build still surfaces PyInstaller's error

## Comments
