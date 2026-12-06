# Bus plan stable stations — SDD progress

Plan: `docs/superpowers/plans/2026-12-06-bus-plan-stable-stations.md`

## Ledger

- Task 1: complete in working tree (models + test_bus_models). pytest/git blocked by host STATUS_DLL_INIT_FAILED. Review: spec fields present.
- Task 2: complete in working tree (`snap_to_landmark_geometry` + tests). No pytest run.
- Task 3: complete in working tree (`run_bus_optimize` first-solve, S1 start, cap 5).
- Task 4: complete in working tree (`apply_locked_plan` + tests + optimize locked path).
- Task 5: complete in working tree (API stations/reset, UI reset button, landmark popup).

## Blocker

Shell cannot spawn processes (`0xC0000142`). Commits and pytest not executed. User should run:

```
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py tests\test_landmark_snap.py tests\test_bus_plan.py tests\test_bus_optimize.py -v
```

Then restart API and Web, Optimize, then Optimize دوباره.

## Minor findings (roll up)

- Drag-snap of stations deferred (plan YAGNI).
- SDD subagents could not run tests; controller continued inline after Task 1 BLOCKED.

## Addendum

- Arterial-only bus corridor geometry (choice A): `arterial_route.py`; no alley OSRM fallback. Spec updated.
