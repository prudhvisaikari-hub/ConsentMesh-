"""Generates clearly labelled SIMULATED study CSV data for testing ConsentMesh analysis scripts.

IMPORTANT: Output is purely synthetic simulation data (data_origin=SIMULATED).
Do NOT cite or report simulated numbers as empirical study results.
"""
from __future__ import annotations

import argparse
import csv
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

CONDITION_ORDERS = [
    ["A", "B", "C"],
    ["B", "C", "A"],
    ["C", "A", "B"],
    ["A", "C", "B"],
    ["C", "B", "A"],
    ["B", "A", "C"],
]
DATASET_ORDERS = [
    ["d1", "d2", "d3"],
    ["d2", "d3", "d1"],
    ["d3", "d1", "d2"],
]


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def simulate(n_participants: int, seed: int, out_path: Path) -> None:
    rng = np.random.default_rng(seed)
    t0 = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)

    # Arbitrary simulation parameters strictly for pipeline testing (NOT expected real effects!)
    det_logit = {"A": 0.0, "B": 0.7, "C": 1.1}
    fa_logit = {"A": -2.0, "B": -2.2, "C": -2.1}
    rt_log_mu = {"A": 8.1, "B": 8.35, "C": 8.5}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "data_origin",
                "event_id",
                "session_id",
                "participant_id",
                "order_code",
                "position",
                "condition",
                "dataset_id",
                "base_model",
                "event_type",
                "item_id",
                "decision",
                "reaction_time_ms",
                "evidence_expanded",
                "challenged",
                "seeded_error",
                "correct_detection",
                "false_alarm",
                "timestamp",
            ]
        )
        eid = 1
        for p_idx in range(n_participants):
            pid = f"SIM_P{p_idx + 1:02d}"
            sid = f"sim-st-{p_idx + 1:03d}"
            order = CONDITION_ORDERS[p_idx % len(CONDITION_ORDERS)]
            ds_order = DATASET_ORDERS[p_idx % len(DATASET_ORDERS)]
            order_code = "".join(order)
            u_det = float(rng.normal(0.0, 0.55))
            u_fa = float(rng.normal(0.0, 0.45))
            u_rt = float(rng.normal(0.0, 0.25))

            for pos, (cond, ds_id) in enumerate(zip(order, ds_order)):
                err_items = set(rng.choice(np.arange(1, 21), size=5, replace=False).tolist())
                for item_num in range(1, 21):
                    is_err = item_num in err_items
                    if is_err:
                        caught = bool(rng.random() < _sigmoid(det_logit[cond] + 0.05 * pos + u_det))
                        fa = False
                        decision = "reject" if caught else "accept"
                    else:
                        caught = False
                        fa = bool(rng.random() < _sigmoid(fa_logit[cond] + 0.02 * pos + u_fa))
                        decision = "reject" if fa else "accept"

                    rt_ms = int(max(400, math.exp(rt_log_mu[cond] - 0.04 * pos + u_rt + rng.normal(0.0, 0.30))))
                    ev_exp = bool(cond in {"B", "C"} and rng.random() < (0.55 if cond == "B" else 0.70))
                    challenged = bool(decision == "reject" and rng.random() < 0.35)
                    ts = (t0 + timedelta(seconds=eid * 7)).isoformat()

                    writer.writerow(
                        [
                            "SIMULATED",
                            eid,
                            sid,
                            pid,
                            order_code,
                            pos,
                            cond,
                            ds_id,
                            "SIMULATED_MODEL",
                            "decision",
                            f"{ds_id}-{item_num:02d}",
                            decision,
                            rt_ms,
                            ev_exp,
                            challenged,
                            is_err,
                            caught,
                            fa,
                            ts,
                        ]
                    )
                    eid += 1

    print(f"Wrote {eid - 1} SIMULATED rows ({n_participants} simulated participants) to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=24, help="Number of simulated participants (placeholder; real N is [PENDING])")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("simulated_study_events.csv"))
    args = parser.parse_args()
    simulate(args.n, args.seed, args.out)
