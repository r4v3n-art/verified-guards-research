# Reproduction and evidence

Run commands from the repository root. The default `./scripts/replay.sh` needs only Python 3.10+ and `sha256sum` or `shasum`. It is offline and read-only.

| Evidence | Public check | Not part of the check |
| --- | --- | --- |
| Graph diagnostic | Rebuild original synthetic cases, check recorded selections, recompute failure certificates, and run the deterministic leaf/cycle reference on all 18 encodings | Parse original replies or reproduce model timing |
| Synthetic circuits | Rebuild cases from seeds; validate gate-set guards and sampled rows using an independent Z3 encoding | Rerun the historical timed study or generate model proposals |
| Paired Python and ReAnchor | Compare paired counts; audit per-call test and token counts on anonymized runs | Original test prompts, submissions, third-party exercises, or grading |
| Finite SAT-walk pilot | Sum attempt, violation and veto flags across anonymous trials | Inference and the original pilot environment |
| Terminal-Bench summaries | Aggregate anonymous scored trials and repeat the paired advisory analysis | Task files, live shell interactions, and provider infrastructure |

The graph reference supplies fresh deterministic checks, not a timing comparison with the historical model. Circuit certificate coverage is not a model solve rate. The Terminal-Bench advisory registry is not a deterministic veto, and unreleased trials are not imputed as failures.

## Linux/Docker offline replay

```sh
docker build -t verified-guards-replay .
docker run --rm --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --mount "type=bind,source=$PWD,target=/repo,readonly" verified-guards-replay
```

Image provisioning requires network access, but the replay does not. The image uses [pinned Linux wheels](../research/circuit_repair/requirements-replay-linux.txt), mounts the checkout read-only, and checks the same certificates as the native route.

## Native circuit replay

Use Python 3.12. The [native dependency file](../research/circuit_repair/requirements.txt) pins the historical SAT/Z3 versions, tested on Apple Silicon.

```sh
python3.12 -m venv .venv-circuit
.venv-circuit/bin/python -m pip install -r research/circuit_repair/requirements.txt
PYTHON=.venv-circuit/bin/python ./scripts/replay.sh --circuit
```

Expected development results include 4/12 guards from exhaustive traces and 11/12 from joint SAT with 16 sampled rows.

## Provenance

The [original-evidence digest map](../evidence/original-sha256.tsv) identifies source files by hash and maps them to corresponding public artifacts. Except for the unchanged Lean file, the projections deliberately differ from the original inputs. [ARTIFACTS.sha256](../ARTIFACTS.sha256) and [paper/SHA256SUMS](../paper/SHA256SUMS) verify the actually distributed files. Original raw materials remain undistributed. The paper links to the upstream publications documenting the benchmarks.
