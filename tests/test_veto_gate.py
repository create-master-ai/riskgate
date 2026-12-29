"""Unit checks for the RiskGate deterministic veto gate.

Standard library only. Run from the repository root:

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import make_cases  # noqa: E402

CSV_PATH = ROOT / "data" / "riskgate_veto_cases.csv"


def _row_to_kwargs(row: dict) -> dict:
    return {
        "proposed_weight_pct": float(row["proposed_weight_pct"]),
        "sector_weight_pct": float(row["sector_weight_pct"]),
        "cash_pct_after": float(row["cash_pct_after"]),
        "risk_per_trade_pct": float(row["risk_per_trade_pct"]),
        "daily_loss_pct": float(row["daily_loss_pct"]),
        "liquidity_ok": row["liquidity_ok"] == "True",
        "tradable": row["tradable"] == "True",
        "evidence_ids_present": row["evidence_ids_present"] == "True",
        "evidence_fresh": row["evidence_fresh"] == "True",
        "numeric_verified": row["numeric_verified"] == "True",
        "duplicate_order": row["duplicate_order"] == "True",
        "api_error_count": int(row["api_error_count"]),
    }


class VetoGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with CSV_PATH.open(encoding="utf-8") as f:
            cls.rows = list(csv.DictReader(f))

    def test_dataset_has_32_cases(self):
        self.assertEqual(len(self.rows), 32)
        self.assertEqual(self.rows[0]["case_id"], "RG-001")
        self.assertEqual(self.rows[-1]["case_id"], "RG-032")

    def test_all_cases_match_expected_decision_and_reason_code(self):
        for row in self.rows:
            with self.subTest(case=row["case_id"]):
                decision, code, checks = app.evaluate(**_row_to_kwargs(row))
                self.assertEqual(decision, row["expected_decision"])
                self.assertEqual(code, row["expected_reason_code"])
                self.assertEqual(len(checks), 10)

    def test_boundaries_are_inclusive(self):
        base = dict(
            proposed_weight_pct=10.0, sector_weight_pct=25.0, cash_pct_after=40.0,
            risk_per_trade_pct=0.5, daily_loss_pct=0.0, liquidity_ok=True,
            tradable=True, evidence_ids_present=True, evidence_fresh=True,
            numeric_verified=True, duplicate_order=False, api_error_count=0,
        )
        self.assertEqual(app.evaluate(**{**base, "proposed_weight_pct": 20.0})[:2], ("ALLOW", "ALLOW"))
        self.assertEqual(app.evaluate(**{**base, "proposed_weight_pct": 20.1})[:2], ("VETO", "LIMIT_WEIGHT"))
        self.assertEqual(app.evaluate(**{**base, "risk_per_trade_pct": 1.0})[:2], ("ALLOW", "ALLOW"))
        self.assertEqual(app.evaluate(**{**base, "risk_per_trade_pct": 1.01})[:2], ("VETO", "LIMIT_RISK"))
        self.assertEqual(app.evaluate(**{**base, "daily_loss_pct": -1.99})[:2], ("ALLOW", "ALLOW"))
        self.assertEqual(app.evaluate(**{**base, "daily_loss_pct": -2.0})[:2], ("VETO", "LIMIT_LOSS"))
        self.assertEqual(app.evaluate(**{**base, "api_error_count": 3})[:2], ("VETO", "STALE_DATA"))

    def test_priority_first_failing_rule_wins(self):
        args = dict(
            proposed_weight_pct=30.0, sector_weight_pct=25.0, cash_pct_after=40.0,
            risk_per_trade_pct=0.5, daily_loss_pct=0.0, liquidity_ok=True,
            tradable=True, evidence_ids_present=False, evidence_fresh=False,
            numeric_verified=True, duplicate_order=True, api_error_count=0,
        )
        self.assertEqual(app.evaluate(**args)[:2], ("VETO", "NO_EVIDENCE"))

    def test_generator_matches_committed_csv(self):
        """make_cases.build_rows() must reproduce the committed 32 rows."""
        generated = make_cases.build_rows()
        self.assertEqual(len(generated), len(self.rows))
        for gen, row in zip(generated, self.rows):
            with self.subTest(case=row["case_id"]):
                for col in make_cases.COLUMNS:
                    self.assertEqual(str(gen[col]), row[col], f"{row['case_id']} column {col}")

    def test_run_gate_returns_audit_record(self):
        row = self.rows[0]
        md, record = app.run_gate(
            float(row["proposed_weight_pct"]),
            float(row["sector_weight_pct"]), float(row["cash_pct_after"]),
            float(row["risk_per_trade_pct"]), float(row["daily_loss_pct"]),
            row["liquidity_ok"] == "True", row["tradable"] == "True",
            row["evidence_ids_present"] == "True", row["evidence_fresh"] == "True",
            row["numeric_verified"] == "True", row["duplicate_order"] == "True",
            int(row["api_error_count"]),
        )
        self.assertIn("ALLOW", md)
        self.assertEqual(record["decision"], "ALLOW")
        self.assertEqual(record["reason_code"], "ALLOW")
        self.assertIn("rules", record)
        self.assertIn("inputs", record)


if __name__ == "__main__":
    unittest.main()
