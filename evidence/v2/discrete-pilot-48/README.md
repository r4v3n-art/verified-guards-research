# December 2026 Discrete Repair diagnostic

A separate, single-seed diagnostic (12 untouched frozen instances, four arms, seed 101, eight calls per trial). This is not the full Stage 2 sweep. Model: Qwen3.5-9B BF16, revision recorded in `manifest.json`, thinking enabled with a 4,096-token cap. The transport timeout was 900 seconds, with no retries. All 48 trials finished (exit 0). No inference is needed to audit the archived results.

| Arm | Solves | Model calls | Valid proposals / verifier calls | Repeat proposals | Guard blocks |
|---|---:|---:|---:|---:|---:|
| Continue | 5/12 | 81 | 8 | 0 | 0 |
| Continue + guard | 5/12 | 81 | 8 | 0 | 0 |
| ReAnchor | 1/12 | 89 | 2 | 0 | 0 |
| ReAnchor + guard | 1/12 | 89 | 2 | 0 | 0 |

Of 340 model calls, 320 were malformed: 204 hit the cap without a final answer, 56 failed JSON parsing, and 60 failed schema validation. All 12 pairs tied on verifier calls in each prompt mode; zero calls were saved. The guard had no repeat to intercept. The study does not estimate a guard effect or establish seed robustness. Peak MLX allocation was 17.78 GiB; no swap was observed.

Read-only replay of the 116 non-cap rejects found six of the 56 JSON rejects contained a single distinct embedded object that passed the frozen duplicate-key and task-schema checks; four candidates passed the verifier. The heuristic can select embedded examples, and this is not a counterfactual solve count. All 60 schema rejects used invalid vertex identifiers; 46 also used invalid non-Boolean, non-string bit values, and four others included extra top-level keys. Parser relaxation alone does not address the output bottleneck.

The initial full Stage 2 attempt completed zero trials before exit; the recovered full sweep stopped after eight completed trials on a five-minute transport timeout, with an unresolved call. They are not included in the 48-trial dataset. No further runs are planned.

`live/steps.jsonl` is the untouched scored step log, including raw synthetic-task model replies. `scripted/` is a separately labelled wiring check, not model evidence. `ORIGINALS.sha256` fingerprints the original pilot directory (excluding lock files); machine-specific launcher, process/memory snapshots and SQLite journals remain in the private original archive. The public server log replaces the local path with a placeholder. The committed pilot driver is provenance for the historic launch; it is not a portable launch command.

Recompute the scored statistics from repository root:

```sh
out=$(mktemp -d)
python3 -B -m analysis.compute_stats evidence/v2/discrete-pilot-48/live/steps.jsonl --json "$out/stats.json" --markdown "$out/stats.md"
diff -u evidence/v2/discrete-pilot-48/live/stats.json "$out/stats.json"
diff -u evidence/v2/discrete-pilot-48/live/stats.md "$out/stats.md"
```
