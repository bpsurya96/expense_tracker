"""
Unit Tests for Phase 6: Deterministic Bank SMS Parsing
Covers:
- Axis Bank (Card & UPI)
- IDFC FIRST Bank
- HDFC Bank (Card & UPI)
- IndusInd Bank
- ICICI Bank
- Available balance & credit limit false-positive protection
- Refunds, OTP alerts, and CategorisationAgent AI-invention guard
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ai.agents.categorisation_agent import CategorisationAgent, CategorisationSchema
from backend.services.sms_parser import parse_bank_sms
from tests.fixtures.anonymized_fixtures import SYNTHETIC_SMS_FIXTURES


class TestBankSMSParser(unittest.TestCase):
    def test_01_axis_card_and_upi(self):
        card = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["axis_card"])
        self.assertTrue(card["parsed_ok"])
        self.assertEqual(card["bank_name"], "Axis Bank")
        self.assertEqual(card["amount"], 450.0)
        self.assertEqual(card["transaction_date"], "2026-11-20")
        self.assertEqual(card["transaction_time"], "14:32")
        self.assertIn("Swiggy", card["merchant"])
        self.assertEqual(card["masked_account"], "XX1234")
        self.assertEqual(card["transaction_type"], "CARD")
        self.assertTrue(card["is_spend"])
        self.assertEqual(card["category_hint"], "Groceries")

        upi = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["axis_upi"])
        self.assertTrue(upi["parsed_ok"])
        self.assertEqual(upi["bank_name"], "Axis Bank")
        self.assertEqual(upi["amount"], 185.0)
        self.assertEqual(upi["transaction_date"], "2026-11-21")
        self.assertEqual(upi["transaction_time"], "09:15")
        self.assertEqual(upi["merchant"].upper(), "BLINKIT")
        self.assertEqual(upi["masked_account"], "XX9876")
        self.assertEqual(upi["transaction_type"], "UPI")
        self.assertEqual(upi["category_hint"], "Groceries")

    def test_02_idfc_hdfc_indusind_icici(self):
        idfc = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["idfc_first_upi"])
        self.assertEqual(idfc["bank_name"], "IDFC FIRST Bank")
        self.assertEqual(idfc["amount"], 320.0)
        self.assertEqual(idfc["transaction_date"], "2026-11-22")
        self.assertEqual(idfc["transaction_time"], "18:45")
        self.assertEqual(idfc["merchant"].upper(), "ZEPTO")
        self.assertEqual(idfc["masked_account"], "XX4321")

        hdfc = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["hdfc_card"])
        self.assertEqual(hdfc["bank_name"], "HDFC Bank")
        self.assertEqual(hdfc["amount"], 1249.5)
        self.assertEqual(hdfc["transaction_date"], "2026-11-19")
        self.assertEqual(hdfc["transaction_time"], "20:10")
        self.assertIn("Amazon", hdfc["merchant"])

        hdfc_upi = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["hdfc_upi"])
        self.assertEqual(hdfc_upi["bank_name"], "HDFC Bank")
        self.assertEqual(hdfc_upi["amount"], 64.0)
        self.assertIn("AMUL", hdfc_upi["merchant"].upper())

        indus = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["indusind_card"])
        self.assertEqual(indus["bank_name"], "IndusInd Bank")
        self.assertEqual(indus["amount"], 799.0)
        self.assertIn("Apollo", indus["merchant"])
        self.assertEqual(indus["category_hint"], "Health")

        icici = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["icici_debit"])
        self.assertEqual(icici["bank_name"], "ICICI Bank")
        self.assertEqual(icici["amount"], 540.0)
        self.assertIn("UBER", icici["merchant"].upper())
        self.assertEqual(icici["category_hint"], "Travel")

    def test_03_balance_credit_limit_otp_and_refund_guards(self):
        bal_only = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["balance_only_alert"])
        self.assertFalse(bal_only["parsed_ok"])
        self.assertIsNone(bal_only["amount"])

        otp = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["otp_alert"])
        self.assertFalse(otp["parsed_ok"])
        self.assertIsNone(otp["amount"])
        self.assertFalse(otp["is_spend"])

        refund = parse_bank_sms(SYNTHETIC_SMS_FIXTURES["refund_credit"])
        self.assertEqual(refund["amount"], 250.0)
        self.assertFalse(refund["is_spend"])
        self.assertEqual(refund["transaction_type"], "REFUND")

    def test_04_categorisation_agent_deterministic_and_no_ai_invention(self):
        mock_adapter = MagicMock()
        agent = CategorisationAgent(model_adapter=mock_adapter)

        # Known Axis UPI Blinkit SMS with deterministic_first -> resolved deterministically WITHOUT calling Ollama!
        res_det = agent.execute({"raw_sms": SYNTHETIC_SMS_FIXTURES["axis_upi"], "sms_amount": 185.0, "deterministic_first": True})
        self.assertTrue(res_det["ok"])
        self.assertEqual(res_det["model_used"], "deterministic_sms_parser")
        self.assertEqual(res_det["data"]["category"], "Groceries")
        mock_adapter.chat_structured.assert_not_called()

        # Unknown merchant -> AI fallback allowed for category, but AI cannot invent a fake merchant!
        mock_adapter.chat_structured.return_value = {
            "ok": True,
            "structured": CategorisationSchema(
                merchant="Hallucinated Luxury Store",
                category="Shopping",
                is_spend=True,
                summary="Card debit",
                confidence=0.8,
            ),
            "model": "qwen3.5:4b",
        }
        res_unk = agent.execute({
            "raw_sms": "INR 500.00 debited from A/c XX1122 on 25-11-26.",
            "sms_amount": 500.0,
        })
        self.assertTrue(res_unk["ok"])
        self.assertEqual(res_unk["data"]["merchant"], "Unknown")

    def test_05_long_mask_and_debit_credited_to_transfer(self):
        res = parse_bank_sms(
            "Your a/c no. XXXXXXXX6705 is debited for Rs.684.00 on 05-12-2026 and credited to a/c no. XXXXXXXX5583 (UPI Ref no 133773423341)"
        )
        self.assertTrue(res["is_spend"])
        self.assertEqual(res["masked_account"], "XX6705")
        self.assertEqual(res["payment_mode"], "UPI")


if __name__ == "__main__":
    unittest.main()
