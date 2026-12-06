# Task 1 report — Contract

## Status

BLOCKED

Implementation is in the working tree. Tests were not executed and no commit was created because every process spawn in this session exits immediately with `3221225794` (`0xC0000142`, STATUS_DLL_INIT_FAILED). That includes `echo`, `py -3`, the venv `python.exe -m pytest`, and `git status`. Retried foreground and background. Nothing to fix in the repo for that crash.

## What changed

- `apps/api/tests/test_bus_models.py` — created with the three tests from the brief (constants, default empty unlocked plan, locked station fields).
- `apps/api/app/models.py`
  - Next to `BUS_CAPACITY`: `BUS_MAX_STATIONS = 5`, `BUS_NEW_STATION_MIN_M = 700.0`, `BUS_EMPTY_STATION_KEEP_M = 600.0`, `BUS_LANDMARK_NEAR_M = 400.0`, then existing weights.
  - `LandmarkKind` literal as specified.
  - `BusStation` moved above `BusOptimizeRequest`, with `on_arterial: bool = False` and `landmark_kind: LandmarkKind = "none"`.
  - `BusOptimizeRequest.stations` (`Field(default_factory=list)`) and `reset_stations: bool = False`. Existing unique-id and fleet-capacity validators left in place.
  - `BusOptimizeMetrics.stations_locked: bool = False`. `stations_snapped` was already present and was not duplicated.
- `apps/api/app/domain/bus_stations.py` — not edited. It already imports `BUS_MAX_STATIONS` from `models`; defining the constant is what unblocks that import. The commit step names only `models.py` and `test_bus_models.py`.

## TDD

The failing-test file was written before the model edit. The red run never produced a pytest assertion failure: the interpreter did not start. Green run of `tests/test_bus_models.py` and `tests/test_bus_optimize.py` was not obtained for the same reason.

## Commit

Not created. Intended command (not run):

```
git add apps/api/app/models.py apps/api/tests/test_bus_models.py
git commit -m "feat(bus): add locked-plan request fields and station landmark metadata"
```

Do not `git add -A`. The tree has many unrelated dirty files.

## Self-review

- Values match the brief.
- Validators on buses/passengers/capacity are unchanged.
- `BusStation` is defined before `BusOptimizeRequest`, so the `stations` annotation does not need a forward ref.
- `landmark_kind` default `"none"` is in `LandmarkKind`.
- No tests assert `BUS_LANDMARK_NEAR_M` or `stations_locked`; both are still on the model as the brief requires.
- Request docstring still says one station; the brief did not ask to change it.

## Next step

Re-run from `apps/api`:

```
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py tests\test_bus_optimize.py -v
```

Then commit only the two files above with the message in the brief.
