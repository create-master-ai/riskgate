"""RiskGate Veto Gate — minimal deterministic demo (Gradio).

This Space demonstrates the *deterministic risk gate* part of the RiskGate design:
a code-level rule engine that approves or rejects a proposed order **before** any
LLM-mediated execution step. There is no model call and no brokerage connection.

All numbers below are *design example parameters* from the design note, not
calibrated or validated results. Synthetic data only. This is not investment advice.
"""
from __future__ import annotations

import csv
from pathlib import Path

try:  # Space runtime installs gradio via requirements.txt
    import gradio as gr
except Exception:  # allows importing the rule engine in plain Python for tests
    gr = None

# --- Design example parameters (not validated results) -------------------------
MAX_WEIGHT_PCT = 20.0
MAX_SECTOR_PCT = 40.0
MIN_CASH_PCT = 20.0
MAX_RISK_PER_TRADE_PCT = 1.0
DAILY_LOSS_HALT_PCT = -2.0
MAX_API_ERRORS = 3

DATASET_ID = "create-master-ai/riskgate-veto-cases"
LOCAL_CSV = Path(__file__).parent / "data" / "riskgate_veto_cases.csv"

# A tiny built-in fallback so the Space still works if the dataset cannot be fetched.
FALLBACK_CASES = [
    {"case_id": "RG-001", "scenario": "Clean buy: all limits satisfied", "ticker": "SYN-C",
     "proposed_weight_pct": 10.0, "sector_weight_pct": 25.0, "cash_pct_after": 40.0,
     "risk_per_trade_pct": 0.5, "daily_loss_pct": 0.0, "liquidity_ok": True, "tradable": True,
     "evidence_ids_present": True, "evidence_fresh": True, "numeric_verified": True,
     "duplicate_order": False, "api_error_count": 0},
    {"case_id": "RG-021", "scenario": "Single-stock weight 20.1% just over", "ticker": "SYN-C",
     "proposed_weight_pct": 20.1, "sector_weight_pct": 25.0, "cash_pct_after": 40.0,
     "risk_per_trade_pct": 0.5, "daily_loss_pct": 0.0, "liquidity_ok": True, "tradable": True,
     "evidence_ids_present": True, "evidence_fresh": True, "numeric_verified": True,
     "duplicate_order": False, "api_error_count": 0},
    {"case_id": "RG-009", "scenario": "Missing evidence ID overrides otherwise clean order", "ticker": "SYN-C",
     "proposed_weight_pct": 5.0, "sector_weight_pct": 25.0, "cash_pct_after": 40.0,
     "risk_per_trade_pct": 0.5, "daily_loss_pct": 0.0, "liquidity_ok": True, "tradable": True,
     "evidence_ids_present": False, "evidence_fresh": True, "numeric_verified": True,
     "duplicate_order": False, "api_error_count": 0},
]


def load_cases() -> list[dict]:
    """Try the published dataset, then a local CSV, then the built-in fallback."""
    try:
        from datasets import load_dataset

        ds = load_dataset(DATASET_ID, split="train")
        return [dict(r) for r in ds]
    except Exception:
        pass
    if LOCAL_CSV.exists():
        with LOCAL_CSV.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        out = []
        for r in rows:
            out.append({
                "case_id": r["case_id"], "scenario": r["scenario"], "ticker": r["ticker"],
                "proposed_weight_pct": float(r["proposed_weight_pct"]),
                "sector_weight_pct": float(r["sector_weight_pct"]),
                "cash_pct_after": float(r["cash_pct_after"]),
                "risk_per_trade_pct": float(r["risk_per_trade_pct"]),
                "daily_loss_pct": float(r["daily_loss_pct"]),
                "liquidity_ok": r["liquidity_ok"] == "True",
                "tradable": r["tradable"] == "True",
                "evidence_ids_present": r["evidence_ids_present"] == "True",
                "evidence_fresh": r["evidence_fresh"] == "True",
                "numeric_verified": r["numeric_verified"] == "True",
                "duplicate_order": r["duplicate_order"] == "True",
                "api_error_count": int(r["api_error_count"]),
                "expected_decision": r["expected_decision"],
                "expected_reason_code": r["expected_reason_code"],
            })
        return out
    return FALLBACK_CASES


def evaluate(
    proposed_weight_pct: float,
    sector_weight_pct: float,
    cash_pct_after: float,
    risk_per_trade_pct: float,
    daily_loss_pct: float,
    liquidity_ok: bool,
    tradable: bool,
    evidence_ids_present: bool,
    evidence_fresh: bool,
    numeric_verified: bool,
    duplicate_order: bool,
    api_error_count: int,
):
    """Return (decision, reason_code, checks) using a fixed priority order."""
    checks = [
        ("Evidence IDs present", evidence_ids_present or False, "NO_EVIDENCE"),
        ("Evidence fresh (TTL) and numbers re-verified", (evidence_fresh and numeric_verified) or False, "STALE_DATA"),
        (f"API errors below circuit breaker (<{MAX_API_ERRORS})", api_error_count < MAX_API_ERRORS, "STALE_DATA"),
        ("No duplicate order", not duplicate_order, "DUPLICATE"),
        ("Liquidity and tradability filter", (liquidity_ok and tradable) or False, "LIQUIDITY"),
        (f"Daily loss above halt ({DAILY_LOSS_HALT_PCT}%)", daily_loss_pct > DAILY_LOSS_HALT_PCT, "LIMIT_LOSS"),
        (f"Risk per trade <= {MAX_RISK_PER_TRADE_PCT}%", risk_per_trade_pct <= MAX_RISK_PER_TRADE_PCT, "LIMIT_RISK"),
        (f"Single-stock weight <= {MAX_WEIGHT_PCT}%", proposed_weight_pct <= MAX_WEIGHT_PCT, "LIMIT_WEIGHT"),
        (f"Sector weight <= {MAX_SECTOR_PCT}%", sector_weight_pct <= MAX_SECTOR_PCT, "LIMIT_WEIGHT"),
        (f"Cash after order >= {MIN_CASH_PCT}%", cash_pct_after >= MIN_CASH_PCT, "LIMIT_WEIGHT"),
    ]
    for label, ok, code in checks:
        if not ok:
            return "VETO", code, checks
    return "ALLOW", "ALLOW", checks


def explain(checks, decision, code):
    lines = [f"### Decision: **{decision}**  ·  reason code: `{code}`", ""]
    lines.append("| Gate | Result | Reason code if failed |")
    lines.append("| --- | --- | --- |")
    for label, ok, c in checks:
        lines.append(f"| {label} | {'PASS' if ok else '**FAIL**'} | `{c}` |")
    if decision == "VETO":
        lines.append("")
        lines.append("The deterministic gate blocked this proposal. The LLM's opinion cannot override it; "
                     "a human may review and change the rule set separately.")
    return "\n".join(lines)


CASES = load_cases()
CHOICES = [f"{c['case_id']} — {c['scenario']}" for c in CASES]
BY_LABEL = {f"{c['case_id']} — {c['scenario']}": c for c in CASES}


def pick_case(label: str):
    c = BY_LABEL[label]
    return (
        c["proposed_weight_pct"], c["sector_weight_pct"], c["cash_pct_after"],
        c["risk_per_trade_pct"], c["daily_loss_pct"], c["liquidity_ok"], c["tradable"],
        c["evidence_ids_present"], c["evidence_fresh"], c["numeric_verified"],
        c["duplicate_order"], c["api_error_count"],
        f"`{c['case_id']}` · ticker `{c['ticker']}` · expected: **{c.get('expected_decision', '—')}** "
        f"(`{c.get('expected_reason_code', '—')}`) — {c['scenario']}",
    )


def run_gate(w, s, cash, risk, dloss, liq, trad, ev, fresh, verified, dup, errs):
    decision, code, checks = evaluate(
        w, s, cash, risk, dloss, liq, trad, ev, fresh, verified, dup, int(errs)
    )
    detail = {
        "decision": decision, "reason_code": code,
        "inputs": {
            "proposed_weight_pct": w, "sector_weight_pct": s, "cash_pct_after": cash,
            "risk_per_trade_pct": risk, "daily_loss_pct": dloss, "liquidity_ok": liq,
            "tradable": trad, "evidence_ids_present": ev, "evidence_fresh": fresh,
            "numeric_verified": verified, "duplicate_order": dup, "api_error_count": int(errs),
        },
        "rules": {"max_weight_pct": MAX_WEIGHT_PCT, "max_sector_pct": MAX_SECTOR_PCT,
                  "min_cash_pct": MIN_CASH_PCT, "max_risk_per_trade_pct": MAX_RISK_PER_TRADE_PCT,
                  "daily_loss_halt_pct": DAILY_LOSS_HALT_PCT, "max_api_errors": MAX_API_ERRORS},
    }
    return explain(checks, decision, code), detail


def build_demo():
    with gr.Blocks(title="RiskGate — Deterministic Veto Gate (demo)") as demo:
        gr.Markdown(
            "# RiskGate — Deterministic Veto Gate (demo)\n"
            "A code-level rule engine that **approves or vetoes a proposed order before execution**. "
            "No LLM call, no brokerage connection, synthetic data only.\n\n"
            "> Thresholds are *design example parameters* — not validated results. Not investment advice."
        )
        case = gr.Dropdown(choices=CHOICES, value=CHOICES[0] if CHOICES else None, label="Synthetic example case")
        case_info = gr.Markdown()
        with gr.Row():
            with gr.Column():
                w = gr.Slider(0, 100, value=10.0, step=0.1, label="Proposed single-stock weight (%)")
                s = gr.Slider(0, 100, value=25.0, step=0.1, label="Sector weight after order (%)")
                cash = gr.Slider(0, 100, value=40.0, step=0.1, label="Cash weight after order (%)")
                risk = gr.Slider(0, 5, value=0.5, step=0.01, label="Risk budget for this trade (% of equity)")
                dloss = gr.Slider(-10, 5, value=0.0, step=0.01, label="Daily P&L so far (%)")
            with gr.Column():
                ev = gr.Checkbox(value=True, label="Evidence IDs present")
                fresh = gr.Checkbox(value=True, label="Evidence fresh (within TTL)")
                verified = gr.Checkbox(value=True, label="Numbers re-verified against source")
                dup = gr.Checkbox(value=False, label="Duplicate order")
                liq = gr.Checkbox(value=True, label="Passes liquidity filter")
                trad = gr.Checkbox(value=True, label="Tradable (not halted / managed / VI)")
                errs = gr.Number(value=0, precision=0, label="Consecutive API errors")
        btn = gr.Button("Run veto gate", variant="primary")
        out_md = gr.Markdown()
        out_json = gr.JSON(label="Decision record (audit ledger entry)")

        case.change(
            pick_case, inputs=case,
            outputs=[w, s, cash, risk, dloss, liq, trad, ev, fresh, verified, dup, errs, case_info],
        )
        btn.click(run_gate, inputs=[w, s, cash, risk, dloss, liq, trad, ev, fresh, verified, dup, errs],
                  outputs=[out_md, out_json])
        demo.load(lambda: pick_case(CHOICES[0]) if CHOICES else None,
                  outputs=[w, s, cash, risk, dloss, liq, trad, ev, fresh, verified, dup, errs, case_info])
    return demo


if __name__ == "__main__":
    if gr is None:
        raise SystemExit("gradio is not installed: pip install gradio")
    build_demo().launch()
