# Craft tool: `takes.py` (price, log, check)

`python scripts/film_production/takes.py <command>`. Stdlib only; no network, no GPU, no money. Tests: `tests/test_takes.py`. The method it serves: `pipelines/film/references/craft/generation-method.md`.

| Command | What it does |
|---|---|
| `price --seconds S [--res 480p] [--guide G] [--runs N] [--route fal]` | The price of one generation, and of N runs of it |
| `plan <plan.json>` | Prices every generation in a plan against the plan's `cap_usd`. Refuses a plan with no cap, a generation with no label or no `delivers`, and a total over the cap |
| `log <project> add --job J --label performance\|action\|test --seconds S [--guide G] [--res 480p] ...` | Appends one version to `projects/<p>/takes/log.jsonl`, stamped with model, route, resolution, date and price |
| `log <project> judge --job J --take N [--win ..] [--fail ..] [--verdict ..] [--passed] [--change N]` | Appends the director's call on a version already made: WIN, FAIL, a verdict, or the pass of an asset test. The desk writes the note of Approve or Reject this way, with the ledger change it came with: undone there, it is left out here |
| `log <project> cap --job J --usd X` | Appends the dollar cap the director set for a take |
| `log <project> show [--job J]` | The log, with versions, spend and cap per take |
| `log <project> find <word>...` | Every entry that holds all the words: read it before writing a prompt |
| `check <project> --job J --seconds S [--cap-usd X] [--price-usd X] [--guide G] [--prompt P] [--assets a,b]` | Run before asking for the go. Refuses when the next version (priced from the rates here, or at `--price-usd`, the runner's dry-run figure; a shape the rates cannot price is refused without it) would pass the dollar cap, or when a named asset has no passed test. Notes the count of versions from 5 on (logged here or held by the ledger, each counted once; it refuses on a count only with `--cap-takes N`), wording that tripped a filter before, a test made on another model or route, and the take's last FAIL notes |

## Rules built in

- **Draft unless stated:** `--res` defaults to 480p everywhere.
- **A cap in dollars:** a plan has no price without `cap_usd`. `check` uses `--cap-usd`, else the take's cap recorded with `log cap`, and refuses with neither. With `--uncapped` it notes that there is none and goes on: the desk's own press uses it, after telling the director. Setting or raising a cap, `--uncapped` and `--cap-takes` are the director's word.
- **One variable:** after a take's first version, `--changed` is required: the one thing changed, or `none` for a rerun of the same prompt.
- **Who writes what:** Claude enters `--changed`, `--fact` (what the version shows, with timestamps) and `--flag` (the exact wording a filter refused). `--win`, `--fail`, `--verdict`, `--passed` and a cap hold the director's words and nothing else; the desk app writes them from the director's own buttons (`pipelines/film/references/desk.md`).
- **An asset test** is `--label test --asset NAME`; `--passed` needs `--verdict`.
- **The log is appended, never rewritten.** A version number cannot be logged twice; a `judge` record adds to its version and every reader folds it in.
- `check` passing is not the go. The tool never runs a generation, picks a version or raises a cap.

## The plan file

```json
{"scene": "s01", "cap_usd": 20, "route": "fal", "generations": [
  {"id": "g1", "label": "performance", "delivers": "the two lines at the door", "seconds": 8, "guide": 8, "runs": 3},
  {"id": "g2", "label": "action", "delivers": "the leap to the ledge", "seconds": 5, "guide": 5, "res": "720p"}
]}
```

## Limits

- Rates are fal's of 2026-10-31 and two Replicate figures, held in the script. The runner's dry-run price line is the figure that counts, and the ledger (`fp take`, `fp cost`) stays the record of spend and verdicts; this log adds why a version worked or failed.
- It is not wired into the paid runners: `check` is run by hand before `--go`.
- Locks are not stored by the tool. The council's advice is to build a lock library after one short has finished.
