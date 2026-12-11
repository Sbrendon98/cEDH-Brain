# Mutator tool setup (.tools/)

## How the three tools are set up

- The companion tools from the plans — `crapper`, `dryer`, and `mutator` (unclebob's repositories) — are cloned into `.tools/` at the repository root: `.tools/crapper`, `.tools/dryer`, `.tools/mutator`.
- `.tools/` is git-ignored, so these clones are local-only and disposable.
- `crapper` must sit next to `mutator` (`../crapper`), because that is where the mutator gets namespace and function names.
- Each `git worktree` is created with a CoW clone of the whole tree (including `.tools`, minus `.git`), so every worktree has its **own copy of `.tools` with its own `.venv` environments**. A fix or pin applied in one copy does not affect another.

## Recreating the mutator environment and applying the pin

The launcher creates its venv on first use:

```bash
cd .tools/mutator          # inside a worktree: .worktrees/<name>/.tools/mutator
./mutator                  # first run: python3 -m venv .venv && .venv/bin/pip install -e .
```

Then apply the pin that makes crapper's tree-sitter import work:

```bash
.venv/bin/pip install 'tree-sitter-language-pack==0.5.0'
```

Only that one package was changed; everything else in the venv is what `pip install -e .` installs. (The mutator's own `pyproject.toml` still declares `>=0.7`; 0.5.0 is a deliberate override, not a checkout edit.)

## The error without the pin

`mutator --scan <file>` (or any run) fails with:

```
ImportError: cannot import name 'download' from 'tree_sitter_language_pack'
```

Newer releases of the pack (0.7 through 1.5.0) dropped the `download` API that `crapper/src/crapper/languages/treesitter.py` imports; releases up to 0.5.0 still ship the parsers directly.

## Verify the tool works

From a repository or worktree root:

```bash
.tools/mutator/mutator --scan src/cedh_brain/cli.py
# expected first line:
Scan: 8 mutation sites in src/cedh_brain/cli.py
```

Any file with mutation sites works; `Scan: 0 mutation sites in …` for a site-free file (e.g. `src/cedh_brain/commanders.py`) also proves the import chain is healthy.

## The wrapper's --mutator flag

`scripts/mutate_progress.py` defaults to the nearest runnable `.tools/mutator/mutator` found by walking up from the repository root, so a worktree whose own copy is missing or not runnable falls back to the main repository's copy automatically. `--mutator PATH` overrides this explicitly:

```bash
python scripts/mutate_progress.py --mutator /path/to/main/.tools/mutator/mutator src/cedh_brain/cli.py
```
