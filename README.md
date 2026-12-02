> **Status: Archived (December 2026)**
>
> Across the v1 studies, blocking known failed proposals did not reliably improve solve rates: repeat ≠ intercept ≠ improve.
>
> In the v2 Discrete Repair diagnostic (48 trials, 340 calls with thinking enabled), token-cap truncation and invalid structured outputs dominated: 20/340 calls produced valid proposals and none repeated a known failure. The supported guard claim is scoped duplicate-verifier memoization, not improved search or solve rates.
>
> Preserved for reproducibility and auditability. No further runs are planned. [v2 archive and diagnostic artifacts](https://github.com/r4v3n-art/verified-guards-research/tree/archive-v2/evidence/v2/discrete-pilot-48).

# Verified Guards and Repeated Failures in Agentic Search

Christopher J. Bordeleau · Independent Researcher · November 2026

Why do agents repeat a move after a verifier has already ruled it out? This paper compares prompt feedback with a deterministic gate that blocks known falsified signatures before they reach the verifier. The gate constrains what the harness accepts, not what a model can propose. In the reported studies it blocked many known violations in one setting but did not generally improve solve rates.

[Paper (PDF)](paper/main.pdf) · [LaTeX source](paper/main.tex) · [Lean proof](formal/swarm/SatWalk/SwarmDiagnostic.lean) · [Reproduction and evidence](docs/evidence.md)

## Quick start

With Python 3.10+ and `sha256sum` or `shasum`, run from the repository root:

```sh
./scripts/replay.sh
```

This offline check verifies public-file digests, reconstructs numerical manuscript tables without writing them, rechecks selections on 90 graph runs, and audits the public quantitative projections. It does not request inference, run original benchmark tasks, or execute model-authored code.

[Native circuit certificate checks and Linux/Docker instructions](docs/evidence.md) replay the synthetic circuit guards independently. They require SAT/Z3 dependencies.

## Formal verification

Install Elan and use the committed Lean and Mathlib versions. From the repository root:

```sh
(
  cd formal/swarm
  lake exe cache get Mathlib.Analysis.Real.Sqrt Mathlib.Tactic.Linarith \
    Mathlib.Tactic.Positivity Mathlib.Tactic.FieldSimp Mathlib.Tactic.Ring
)
./scripts/verify.sh
```

The [theorem statements and axiom audit](formal/swarm/CHECK_OUTPUT.txt) state the hypotheses of the one-step overlap bounds.

## Rebuild the paper

Install Tectonic and use `bash paper/build.sh` from the repository root. It regenerates the tables from the included evidence. Rebuilt PDFs can differ in metadata from the distributed binary.

## Scope and licensing

The artifact includes original synthetic fixtures, checked Lean source, and numerical projections of the historical Python, SAT-walk, and Terminal-Bench experiments. It excludes original transcripts, model drafts, third-party benchmark tasks, and live agent runners. The [published provenance hashes](evidence/original-sha256.tsv) identify the original evidence; the distributed checksum manifests verify the actual public files.

[Paper 1](https://github.com/r4v3n-art/sat-feedback-movement) treats the abstract movement cost of oracle-guided search. This work studies proposal acceptance in a single agent loop. Model-tier routing and cache reuse are separate topics.

Cite via [CITATION.cff](CITATION.cff). Original code is [Apache-2.0](LICENSE); the manuscript and its typeset PDF are [CC BY 4.0](paper/LICENSE.md). External works and dependencies retain their own terms.

## v2: unified harness (calibration stage)

The `v2` branch adds a prospective, shared protocol for Aider Polyglot and constrained discrete repair. The v1.0 paper, its underlying evidence, and the archived replay remain available. The new runner is not an Aider leaderboard replication.

**Offline smoke** (Python 3.10+ and Git; no Docker or model required):

```sh
git clone https://github.com/Aider-AI/polyglot-benchmark.git polyglot-benchmark
git -C polyglot-benchmark checkout --detach 7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f
./scripts/replay.sh --v2 polyglot-benchmark runs/scripted-calibration
```

This replays 20 Polyglot tasks and 15 discrete instances with scripted proposals. To test the real Polyglot verifier on those same scripted proposals, build and supply its Docker image:

```sh
docker build -t paper2-v2-verifier:dev harness/verifiers
export PAPER2_V2_IMAGE="$(docker image inspect --format '{{.Id}}' paper2-v2-verifier:dev)"
python3 -m harness.runner --calibrate --dry-run --snapshot polyglot-benchmark --output runs/docker-calibration
```

Use a local Docker daemon with the user's home visible to Docker (including Colima on macOS). Docker is the only execution path for proposed source; no sockets, credentials, or network are passed to the container. Raw candidate and reasoning logs are local, owner-readable only, and must not be committed. The verifier is for non-adversarial coding exercises, not a security benchmark.

**Live calibration only**, after verifying that your own OpenAI-compatible endpoint supports per-call `seed`, thinking-enabled `chat_template_kwargs`, and integer `usage`:

```sh
export PAPER2_V2_ENDPOINT=http://127.0.0.1:8000/v1
python3 -m harness.runner --calibrate --snapshot polyglot-benchmark --output runs/calibration
python3 -m analysis.compute_stats runs/calibration/steps.jsonl \
  --json runs/calibration/stats.json --markdown runs/calibration/stats.md
```

The config in [config/preregistered_v2.yaml](config/preregistered_v2.yaml) is JSON-compatible YAML; match its model alias to your serving configuration and record the tokenizer/weight revision and server build before live work. Credentials, if needed, come from `PAPER2_V2_API_KEY`. Endpoints that silently ignore seed or thinking flags do not qualify. The automated pass/fail band is 25%–55% per suite with one seed, not pooled across suites. Scripted outcomes are labeled and never used to assess this gate. Do not launch `--run` before the protocol and calibration receipts are reviewed.

### What is paired

- **Planned:** 105 Polyglot exercises (Go, JavaScript, Python), 60 generated discrete instances, three model seeds. The deterministic pilot slices are selected before seeing model outcomes by alternating fixture strata and ranking by a seeded hash. The pilot is drawn from the planned cohort; if thresholds or protocol change after live calibration, report the untouched holdout separately and freeze changes before the study.
- **Equal model budgets:** all four arms get up to eight proposals. A veto consumes one model call but saves that opportunity's verifier call. A malformed/capped response still consumes one model call. No transport retries. Stop at the first full pass. Reference validation is done before inference and is not part of the model or trial verifier budget.
- **ReAnchor:** before call 3, replace the first two proposed candidates and their full feedback with a fixed, bounded ledger of dispositions, hashes and feedback. Carry subsequent history normally. Both ReAnchor arms use the same prompt rule; no extra model summarization call. Both guarded arms keep the failure registry across the reset.
- **Signature:** discrete no-ops are removed and edits sorted. Polyglot uses Python ASTs, including type comments, for Python and conservatively normalizes line endings and terminal whitespace for other languages; no unrestricted semantic equivalence claim. Whole-file JSON snapshots are relative to the same immutable task base, eliminating patch-format and ordering differences. A verifier timeout does not register a certified failure.
- **Statistics:** exact paired tests are per task within seed. Same-arm seed discordance describes repeatability; do not pool individual seed/task rows as if independent. Collision estimates use matched-task proposal frequencies (including intercepted proposals) and are not calibrated probability bounds.
- **Attribution:** coding exercises are loaded from the pinned [Aider Polyglot snapshot](https://github.com/Aider-AI/polyglot-benchmark/tree/7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f) by Aider and [Exercism](https://exercism.org); no exercises or reference solutions are redistributed here.
