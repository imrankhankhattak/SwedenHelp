# Experiments

Each folder is one experiment. It holds its own write-up (`README.md`), the code that runs it, and every result it has produced, so later runs can be compared with earlier ones.

**Start with [TRACKER.md](TRACKER.md)**: the status of every experiment, findings waiting to be acted on, gotchas, and the checklist for each run.

| Folder | Question | Status |
|---|---|---|
| [chunking/](chunking/) | Which chunking settings give the best retrieval for SwedenHelp's English pages? | run 1 done (best MRR 0.634 vs prod 0.517) |
| [spelling/](spelling/) | Does fixing spelling and searching again help misspelled questions? | done (14 → 17 of 20) |

## Conventions
- **Results are append-only.** Each run writes `results/<RUN_ID>/` and appends its rows to `results/runs.csv`. Never edit old rows. If the eval set changes, its `eval_sha` changes, and scores with different `eval_sha` values are not comparable.
- **Every run gets a dated entry** in the experiment's `README.md` under "Run log": what changed, the headline numbers, and what you concluded.
- **Numbers come from result files only.** Never write an estimated score into the write-up.
- **Large data stays out of git.** Pages, fetched markdown and the embedding cache live in `data/`, which is gitignored.
