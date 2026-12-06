# Bus optimize hardening — SDD progress

Plan: `docs/superpowers/plans/2026-12-06-bus-optimize-hardening.md`

## Ledger

- Task 1: complete (commits via squash commit 7d4b5d1)
- Task 2: complete
- Task 3: complete
- Task 4: complete (note: shared dest makes leg2 constant for argmin)
- Task 5: complete
- Task 6: complete
- Task 7: complete — bus tests green; commit `7d4b5d1` feat(bus): harden clustering, on-road stations, and metrics

## Minor findings (roll up)

- With a single shared destination, `station→destination` is identical for all buses per cluster, so it does not change optimal bipartite matching; kept in cost per spec.
