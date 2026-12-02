# Paper 2 v2 summary

Each Wilson interval and exact paired test is computed within one seed. Seeds are not independent replications of task selection.

| Suite | Seed | Arm | Solved | Wilson 95% | Repeats / valid | Blocked / repeats | Model calls | Verifier calls | Calls avoided | Tokens | Total seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| discrete_repair | 101 | guarded_continue | 5/12 | 19.3%–68.0% | 0.0% | n/a | 81 | 8 | 0 | 259070 | 9986.08 |
| discrete_repair | 101 | guarded_reanchor | 1/12 | 1.5%–35.4% | 0.0% | n/a | 89 | 2 | 0 | 350169 | 11303.74 |
| discrete_repair | 101 | soft_continue | 5/12 | 19.3%–68.0% | 0.0% | n/a | 81 | 8 | 0 | 259070 | 9279.62 |
| discrete_repair | 101 | soft_reanchor | 1/12 | 1.5%–35.4% | 0.0% | n/a | 89 | 2 | 0 | 350169 | 13480.57 |

Calls avoided count pre-execution blocks, not net verifier calls relative to another arm.

## Paired comparisons

| Suite | Seed | A → B | Pairs | Both | A only | B only | Neither | Unmatched A/B | Δ B–A | Exact p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| discrete_repair | 101 | soft_continue → guarded_continue | 12 | 5 | 0 | 0 | 7 | 0/0 | +0.0% | 1 |
| discrete_repair | 101 | soft_reanchor → guarded_reanchor | 12 | 1 | 0 | 0 | 11 | 0/0 | +0.0% | 1 |
| discrete_repair | 101 | soft_continue → soft_reanchor | 12 | 1 | 4 | 0 | 7 | 0/0 | -33.3% | 0.125 |
| discrete_repair | 101 | guarded_continue → guarded_reanchor | 12 | 1 | 4 | 0 | 7 | 0/0 | -33.3% | 0.125 |

## Empirical cross-collision

Mean of Σ p(x)q(x) over matched tasks with observed valid proposals on both sides. Includes blocked proposals, never pools unrelated task signatures. Descriptive plug-in estimate.

| Suite | A → B | Seeds | Matched tasks | G |
| --- | --- | --- | --- | --- |
| discrete_repair | soft_continue → guarded_continue | 101/101 | 5 | 0.767 |
| discrete_repair | soft_reanchor → guarded_reanchor | 101/101 | 2 | 1.000 |
| discrete_repair | soft_continue → soft_reanchor | 101/101 | 2 | 0.667 |
| discrete_repair | guarded_continue → guarded_reanchor | 101/101 | 2 | 0.667 |
