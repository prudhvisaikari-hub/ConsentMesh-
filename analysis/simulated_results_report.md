# ConsentMesh Mixed-Effects Analysis Report

> **WATERMARK: SIMULATED DATA ONLY — NOT REAL PARTICIPANT RESULTS.**
> Pre-registered model specification status: **`[PENDING]`** (awaiting `docs/execution_pack.md`).

- Input file: `simulated_study_events.csv`
- Decision rows analyzed: `1440` (24 simulated participants)

## Model: `seeded_error_detection` (binomial_logit_random_intercept)
- Converged: `True` | Log-lik: `-220.63` | Random-intercept SD: `0.788`

| Contrast | Estimate | SE | p (unadj.) | p (Holm) |
|---|---:|---:|---:|---:|
| B_vs_A | 0.920 | 0.289 | 0.0015 | 0.0029 |
| C_vs_A | 0.972 | 0.291 | 0.0009 | 0.0026 |
| C_vs_B | 0.052 | 0.301 | 0.8634 | 0.8634 |

## Model: `false_alarm` (binomial_logit_random_intercept)
- Converged: `True` | Log-lik: `-417.72` | Random-intercept SD: `0.656`

| Contrast | Estimate | SE | p (unadj.) | p (Holm) |
|---|---:|---:|---:|---:|
| B_vs_A | -0.105 | 0.226 | 0.6427 | 1.0000 |
| C_vs_A | 0.062 | 0.220 | 0.7794 | 1.0000 |
| C_vs_B | 0.167 | 0.224 | 0.4567 | 1.0000 |

## Model: `log_reaction_time` (gaussian_identity_random_intercept)
- Converged: `True` | Log-lik: `-342.17` | Random-intercept SD: `0.252`

| Contrast | Estimate | SE | p (unadj.) | p (Holm) |
|---|---:|---:|---:|---:|
| B_vs_A | 0.271 | 0.019 | 0.0000 | 0.0000 |
| C_vs_A | 0.401 | 0.019 | 0.0000 | 0.0000 |
| C_vs_B | 0.130 | 0.019 | 0.0000 | 0.0000 |
