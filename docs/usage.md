# Usage

## Mutation runs with a progress bar

Run mutation tests through the wrapper instead of calling the mutator directly:

```bash
.venv/bin/python scripts/mutate_progress.py src/cedh_brain/commanders.py --no-coverage --mutate-all
```

It first asks the mutator for the file's site total (`--scan`), then runs the mutator and shows one in-place line like
`[####------]  42% of 40 selected sites  17/40  killed 16, survived 1  elapsed 1m32s`, refreshed a few times a second (or once every 10 seconds when output is not a terminal). The percentage counts the sites selected for this run — every site under `--mutate-all --no-coverage`, but in a differential run only survivors and sites in changed functions — not the mutator's kill rate. Survivors are printed with their line numbers as they appear and repeated at the end. Several files give a bar per file plus an overall bar.

Exit codes are the mutator's own: `0` all killed, `2` baseline failed, `3` a mutant survived; any other code (a crashed or interrupted run) is returned as it is. If the site total cannot be determined, the bar shows counts without a percentage and says why.
