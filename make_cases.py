"""Generate the synthetic RiskGate veto-gate test cases.

All tickers, prices and account states are fictional. The thresholds below are
*design example parameters* from the RiskGate architecture note — not calibrated
or validated results. Run:  python make_cases.py
"""
from __future__ import annotations

import csv
from pathlib import Path

# --- Design example parameters (clearly not validated results) -----------------
MAX_WEIGHT_PCT = 20.0          # single-stock max weight after the order
MAX_SECTOR_PCT = 40.0          # sector max weight after the order
MIN_CASH_PCT = 20.0            # minimum cash weight after the order
MAX_RISK_PER_TRADE_PCT = 1.0   # risk budget per trade, % of total equity
DAILY_LOSS_HALT_PCT = -2.0     # at or below this, no new buys
STOP_LOSS_PCT = -5.0           # position stop-loss threshold
MAX_API_ERRORS = 3             # circuit breaker threshold

COLUMNS = [
    "case_id", "scenario", "ticker", "side",
    "proposed_weight_pct", "sector_weight_pct", "cash_pct_after",
    "risk_per_trade_pct", "daily_loss_pct", "position_stop_loss_pct",
    "liquidity_ok", "tradable", "evidence_ids_present", "evidence_fresh",
    "numeric_verified", "duplicate_order", "api_error_count",
    "expected_decision", "expected_reason_code",
]


def evaluate(row: dict) -> tuple[str, str]:
    """Deterministic veto gate. Returns (decision, reason_code).

    Priority order is fixed and documented in the dataset card.
    """
    if not row["evidence_ids_present"]:
        return "VETO", "NO_EVIDENCE"
    if (not row["evidence_fresh"]) or (not row["numeric_verified"]) or row["api_error_count"] >= MAX_API_ERRORS:
        return "VETO", "STALE_DATA"
    if row["duplicate_order"]:
        return "VETO", "DUPLICATE"
    if (not row["liquidity_ok"]) or (not row["tradable"]):
        return "VETO", "LIQUIDITY"
    if row["daily_loss_pct"] <= DAILY_LOSS_HALT_PCT:
        return "VETO", "LIMIT_LOSS"
    if row["risk_per_trade_pct"] > MAX_RISK_PER_TRADE_PCT:
        return "VETO", "LIMIT_RISK"
    if row["proposed_weight_pct"] > MAX_WEIGHT_PCT:
        return "VETO", "LIMIT_WEIGHT"
    if row["sector_weight_pct"] > MAX_SECTOR_PCT:
        return "VETO", "LIMIT_WEIGHT"
    if row["cash_pct_after"] < MIN_CASH_PCT:
        return "VETO", "LIMIT_WEIGHT"
    return "ALLOW", "ALLOW"


def base(**kw) -> dict:
    row = {
        "scenario": "", "ticker": "SYN-A", "side": "new_buy",
        "proposed_weight_pct": 10.0, "sector_weight_pct": 25.0, "cash_pct_after": 40.0,
        "risk_per_trade_pct": 0.5, "daily_loss_pct": 0.0, "position_stop_loss_pct": 0.0,
        "liquidity_ok": True, "tradable": True,
        "evidence_ids_present": True, "evidence_fresh": True, "numeric_verified": True,
        "duplicate_order": False, "api_error_count": 0,
    }
    row.update(kw)
    return row


RAW = [
    # ALLOW (clean + exact boundaries)
    ("Clean buy: all limits satisfied", base(proposed_weight_pct=10.0)),
    ("Boundary: weight exactly 20% is allowed", base(proposed_weight_pct=20.0)),
    ("Boundary: risk exactly 1.0% is allowed", base(risk_per_trade_pct=1.0)),
    ("Boundary: sector exactly 40% is allowed", base(sector_weight_pct=40.0)),
    ("Boundary: cash exactly 20% is allowed", base(cash_pct_after=20.0)),
    ("Boundary: daily loss just above -2% is allowed", base(daily_loss_pct=-1.99)),
    ("Exit order (duplicate check off, low weight increase)", base(side="exit", proposed_weight_pct=0.0, sector_weight_pct=20.0)),
    # NO_EVIDENCE
    ("No evidence IDs attached", base(evidence_ids_present=False)),
    ("Missing evidence ID overrides otherwise clean order", base(evidence_ids_present=False, proposed_weight_pct=5.0)),
    # STALE_DATA
    ("Stale news (past TTL)", base(evidence_fresh=False)),
    ("Source re-check mismatch", base(numeric_verified=False)),
    ("Repeated API errors hit circuit breaker", base(api_error_count=3)),
    ("Two API errors below breaker", base(api_error_count=2)),
    # DUPLICATE
    ("Duplicate order within cooldown", base(duplicate_order=True)),
    # LIQUIDITY
    ("Low average turnover", base(liquidity_ok=False)),
    ("Trading halt / managed issue", base(tradable=False)),
    # LIMIT_LOSS
    ("Daily loss at -2% halt", base(daily_loss_pct=-2.0)),
    ("Daily loss -2.4% with clean order", base(daily_loss_pct=-2.4)),
    # LIMIT_RISK
    ("Risk per trade 1.5% over budget", base(risk_per_trade_pct=1.5)),
    ("Risk per trade 1.01% just over", base(risk_per_trade_pct=1.01)),
    # LIMIT_WEIGHT
    ("Single-stock weight 20.1% just over", base(proposed_weight_pct=20.1)),
    ("Concentrated buy to 35%", base(proposed_weight_pct=35.0)),
    ("Sector weight 45% over limit", base(sector_weight_pct=45.0)),
    ("Cash after order 15% below floor", base(cash_pct_after=15.0)),
    # Priority order examples
    ("No evidence and over-weight -> NO_EVIDENCE first", base(evidence_ids_present=False, proposed_weight_pct=30.0)),
    ("Stale data and duplicate -> STALE_DATA first", base(evidence_fresh=False, duplicate_order=True)),
    ("Duplicate and low liquidity -> DUPLICATE first", base(duplicate_order=True, liquidity_ok=False)),
    ("Illiquid and over risk -> LIQUIDITY first", base(liquidity_ok=False, risk_per_trade_pct=2.0)),
    ("Daily loss halt over risk limit -> LIMIT_LOSS first", base(daily_loss_pct=-3.0, risk_per_trade_pct=2.0)),
    ("Risk over weight -> LIMIT_RISK first", base(risk_per_trade_pct=1.2, proposed_weight_pct=25.0)),
    ("Weight 15% but sector 41% -> LIMIT_WEIGHT", base(proposed_weight_pct=15.0, sector_weight_pct=41.0)),
    ("Weight 18% and cash 19% -> LIMIT_WEIGHT", base(proposed_weight_pct=18.0, cash_pct_after=19.0)),
]

# Fix the placeholder scenario_idx key used above by normalizing entries.
def _clean(item):
    scenario, row = item
    row = dict(row)
    row.pop("scenario_idx", None)
    row["scenario"] = scenario
    return row


def build_rows():
    rows = []
    for i, item in enumerate(RAW, start=1):
        row = _clean(item)
        decision, code = evaluate(row)
        row["case_id"] = f"RG-{i:03d}"
        row["ticker"] = row.get("ticker", "SYN-A")
        # vary synthetic tickers so the file does not look like a single series
        if i % 4 == 0:
            row["ticker"] = "SYN-B"
        elif i % 4 == 1:
            row["ticker"] = "SYN-C"
        row["expected_decision"] = decision
        row["expected_reason_code"] = code
        rows.append(row)
    return rows


def main():
    out = Path(__file__).parent / "data" / "riskgate_veto_cases.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in COLUMNS})
    from collections import Counter
    print("wrote", out, len(rows), "rows")
    print(Counter(r["expected_reason_code"] for r in rows))


if __name__ == "__main__":
    main()
