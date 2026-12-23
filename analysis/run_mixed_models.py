"""Pre-registered mixed-effects analysis script (placeholder formulas pending execution_pack.md).

IMPORTANT: Refuses to run unless the caller acknowledges whether input is SIMULATED or REAL.
Fits:
  1. Random-intercept logistic GLMM (Gauss-Hermite quadrature) for seeded-error detection.
  2. Random-intercept logistic GLMM for false-alarm rate on valid suggestions.
  3. Random-intercept linear mixed model (MLE) for log(reaction_time_ms).
Pairwise contrasts (B-A, C-A, C-B) use Wald z-tests with Holm-Bonferroni correction.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logsumexp
from scipy.stats import norm

# 21-point Gauss-Hermite nodes/weights for integrating normal random intercept u_i ~ N(0, sigma_u^2)
GH_X, GH_W = np.polynomial.hermite.hermgauss(21)
GH_Z = GH_X * np.sqrt(2.0)
GH_LOG_W = np.log(GH_W / np.sqrt(np.pi))


def holm_bonferroni(pvals: dict[str, float]) -> dict[str, float]:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    adj: dict[str, float] = {}
    running_max = 0.0
    for rank, (name, p) in enumerate(items):
        val = min(1.0, p * (m - rank))
        running_max = max(running_max, val)
        adj[name] = float(running_max)
    return adj


def _design_matrix(df: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    cond_b = (df["condition"] == "B").astype(float).to_numpy()
    cond_c = (df["condition"] == "C").astype(float).to_numpy()
    pos = df["position"].astype(float).to_numpy()
    X = np.column_stack([np.ones(len(df)), cond_b, cond_c, pos])
    return X, ["intercept_A", "cond_B_vs_A", "cond_C_vs_A", "position"]


def _numeric_hessian(fn, theta: np.ndarray, eps: float = 1e-4) -> np.ndarray:
    k = len(theta)
    H = np.zeros((k, k))
    f0 = fn(theta)
    for i in range(k):
        ei = np.zeros(k)
        ei[i] = eps
        H[i, i] = (fn(theta + ei) - 2.0 * f0 + fn(theta - ei)) / (eps**2)
        for j in range(i + 1, k):
            ej = np.zeros(k)
            ej[j] = eps
            val = (fn(theta + ei + ej) - fn(theta + ei - ej) - fn(theta - ei + ej) + fn(theta - ei - ej)) / (4.0 * eps**2)
            H[i, j] = H[j, i] = val
    return H


def fit_glmm_binomial_ri(df: pd.DataFrame, outcome_col: str) -> dict[str, Any]:
    """Fit random-intercept logistic regression: logit(p_ij) = X_ij beta + u_i, u_i ~ N(0, sigma_u^2)."""
    X, names = _design_matrix(df)
    y = df[outcome_col].astype(float).to_numpy()
    groups = df["participant_id"].to_numpy()
    unique_groups = np.unique(groups)
    grp_slices = [np.where(groups == g)[0] for g in unique_groups]

    def neg_loglik(params: np.ndarray) -> float:
        beta = params[:-1]
        sigma_u = float(np.exp(np.clip(params[-1], -6.0, 3.0)))
        eta_fixed = X @ beta
        total = 0.0
        for idx in grp_slices:
            # Shape: (n_obs_in_group, n_quad)
            eta = eta_fixed[idx, None] + sigma_u * GH_Z[None, :]
            ll_obs = y[idx, None] * eta - np.logaddexp(0.0, eta)
            ll_quad = ll_obs.sum(axis=0) + GH_LOG_W
            total += float(logsumexp(ll_quad))
        return -total

    init = np.zeros(X.shape[1] + 1)
    init[-1] = np.log(0.5)
    res = minimize(neg_loglik, init, method="BFGS")
    H = _numeric_hessian(neg_loglik, res.x)
    cov = np.linalg.pinv(H)
    se = np.sqrt(np.maximum(np.diag(cov), 1e-12))

    beta = res.x[:-1]
    beta_se = se[:-1]
    sigma_u = float(np.exp(res.x[-1]))
    # Contrasts: B-A = beta[1], C-A = beta[2], C-B = beta[2]-beta[1]
    contrasts = {
        "B_vs_A": (beta[1], beta_se[1]),
        "C_vs_A": (beta[2], beta_se[2]),
        "C_vs_B": (beta[2] - beta[1], float(np.sqrt(max(cov[1, 1] + cov[2, 2] - 2 * cov[1, 2], 1e-12)))),
    }
    raw_p = {k: float(2.0 * norm.sf(abs(est / s))) for k, (est, s) in contrasts.items()}
    adj_p = holm_bonferroni(raw_p)

    return {
        "outcome": outcome_col,
        "family": "binomial_logit_random_intercept",
        "n_obs": int(len(df)),
        "n_participants": int(len(unique_groups)),
        "converged": bool(res.success),
        "log_likelihood": float(-res.fun),
        "random_intercept_sd": sigma_u,
        "fixed_effects": {
            n: {
                "estimate": float(b),
                "se": float(s),
                "odds_ratio": float(np.exp(b)),
                "p_unadjusted": float(2.0 * norm.sf(abs(b / s))),
            }
            for n, b, s in zip(names, beta, beta_se)
        },
        "contrasts": {
            k: {
                "log_odds_diff": float(est),
                "se": float(s),
                "odds_ratio": float(np.exp(est)),
                "p_unadjusted": raw_p[k],
                "p_holm": adj_p[k],
            }
            for k, (est, s) in contrasts.items()
        },
        "predicted_prob_at_pos1": {
            "A": float(expit(beta[0] + beta[3])),
            "B": float(expit(beta[0] + beta[1] + beta[3])),
            "C": float(expit(beta[0] + beta[2] + beta[3])),
        },
    }


def fit_lmm_ri(df: pd.DataFrame, outcome_col: str) -> dict[str, Any]:
    """Fit random-intercept linear mixed model via exact block-diagonal MLE."""
    X, names = _design_matrix(df)
    y = df[outcome_col].astype(float).to_numpy()
    groups = df["participant_id"].to_numpy()
    unique_groups = np.unique(groups)
    grp_slices = [np.where(groups == g)[0] for g in unique_groups]
    n = len(df)
    p = X.shape[1]

    def neg_loglik(params: np.ndarray) -> float:
        beta = params[:p]
        sigma_u2 = float(np.exp(2.0 * np.clip(params[p], -6.0, 3.0)))
        sigma_e2 = float(np.exp(2.0 * np.clip(params[p + 1], -6.0, 3.0)))
        r = y - X @ beta
        ll = -0.5 * n * np.log(2.0 * np.pi)
        for idx in grp_slices:
            ri = r[idx]
            ni = len(idx)
            denom = sigma_e2 + ni * sigma_u2
            logdet = (ni - 1) * np.log(sigma_e2) + np.log(denom)
            quad = (np.dot(ri, ri) / sigma_e2) - (sigma_u2 * (ri.sum() ** 2) / (sigma_e2 * denom))
            ll -= 0.5 * (logdet + quad)
        return -ll

    init = np.zeros(p + 2)
    init[0] = float(y.mean())
    init[p] = np.log(0.25)
    init[p + 1] = np.log(0.35)
    bounds = [(None, None)] * p + [(-6.0, 3.0), (-6.0, 3.0)]
    res = minimize(neg_loglik, init, method="L-BFGS-B", bounds=bounds)
    H = _numeric_hessian(neg_loglik, res.x)
    cov = np.linalg.pinv(H)
    se = np.sqrt(np.maximum(np.diag(cov), 1e-12))

    beta = res.x[:p]
    beta_se = se[:p]
    contrasts = {
        "B_vs_A": (beta[1], beta_se[1]),
        "C_vs_A": (beta[2], beta_se[2]),
        "C_vs_B": (beta[2] - beta[1], float(np.sqrt(max(cov[1, 1] + cov[2, 2] - 2 * cov[1, 2], 1e-12)))),
    }
    raw_p = {k: float(2.0 * norm.sf(abs(est / s))) for k, (est, s) in contrasts.items()}
    adj_p = holm_bonferroni(raw_p)

    return {
        "outcome": outcome_col,
        "family": "gaussian_identity_random_intercept",
        "n_obs": int(n),
        "n_participants": int(len(unique_groups)),
        "converged": bool(res.success),
        "log_likelihood": float(-res.fun),
        "random_intercept_sd": float(np.exp(res.x[p])),
        "residual_sd": float(np.exp(res.x[p + 1])),
        "fixed_effects": {
            nm: {"estimate": float(b), "se": float(s), "p_unadjusted": float(2.0 * norm.sf(abs(b / s)))}
            for nm, b, s in zip(names, beta, beta_se)
        },
        "contrasts": {
            k: {
                "diff_log_ms": float(est),
                "se": float(s),
                "ratio_ms": float(np.exp(est)),
                "p_unadjusted": raw_p[k],
                "p_holm": adj_p[k],
            }
            for k, (est, s) in contrasts.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("simulated_results_report.md"))
    parser.add_argument("--json-out", type=Path, default=Path("simulated_results.json"))
    args = parser.parse_args()

    df = pd.read_csv(args.input)
    df = df[df["event_type"] == "decision"].copy()
    is_simulated = ("data_origin" in df.columns) and (df["data_origin"].astype(str).str.upper() == "SIMULATED").all()
    if not is_simulated:
        raise SystemExit("Refusing to proceed: input is not clearly labelled SIMULATED data.")

    for col in ("seeded_error", "correct_detection", "false_alarm"):
        df[col] = df[col].astype(str).str.lower().isin({"true", "1", "yes"})
    df["log_rt_ms"] = np.log(df["reaction_time_ms"].astype(float).clip(lower=1.0))

    det_df = df[df["seeded_error"]].copy()
    fa_df = df[~df["seeded_error"]].copy()

    results = {
        "data_origin": "SIMULATED_DATA_ONLY",
        "pre_registration_status": "[PENDING] — exact formulas await docs/execution_pack.md",
        "models": {
            "seeded_error_detection": fit_glmm_binomial_ri(det_df, "correct_detection"),
            "false_alarm": fit_glmm_binomial_ri(fa_df, "false_alarm"),
            "log_reaction_time": fit_lmm_ri(df, "log_rt_ms"),
        },
    }

    args.json_out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    md = [
        "# ConsentMesh Mixed-Effects Analysis Report",
        "",
        "> **WATERMARK: SIMULATED DATA ONLY — NOT REAL PARTICIPANT RESULTS.**",
        "> Pre-registered model specification status: **`[PENDING]`** (awaiting `docs/execution_pack.md`).",
        "",
        f"- Input file: `{args.input}`",
        f"- Decision rows analyzed: `{len(df)}` ({df['participant_id'].nunique()} simulated participants)",
        "",
    ]
    for key, m in results["models"].items():
        md.append(f"## Model: `{key}` ({m['family']})")
        md.append(f"- Converged: `{m['converged']}` | Log-lik: `{m['log_likelihood']:.2f}` | Random-intercept SD: `{m['random_intercept_sd']:.3f}`")
        md.append("")
        md.append("| Contrast | Estimate | SE | p (unadj.) | p (Holm) |")
        md.append("|---|---:|---:|---:|---:|")
        for ck, cv in m["contrasts"].items():
            est = cv.get("log_odds_diff", cv.get("diff_log_ms"))
            md.append(f"| {ck} | {est:.3f} | {cv['se']:.3f} | {cv['p_unadjusted']:.4f} | {cv['p_holm']:.4f} |")
        md.append("")

    args.out.write_text("\n".join(md), encoding="utf-8")
    print(f"Wrote SIMULATED report to {args.out} and {args.json_out}")


if __name__ == "__main__":
    main()
