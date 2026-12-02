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
