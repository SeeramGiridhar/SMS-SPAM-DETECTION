"""Unit, SQLite DB, multi-device feedback, retraining, and accuracy tests for SMS Guard."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

import app as backend_app
import db
from sms_rules import extract_amount, extract_tx_type, mask_sensitive


class TestSmsRulesAndAccuracy(unittest.TestCase):
    def test_extract_amount(self):
        self.assertEqual(extract_amount("Rs. 1,250.50 debited from A/c XX1234"), 1250.5)
        self.assertEqual(extract_amount("INR 450 credited via UPI"), 450.0)
        self.assertEqual(extract_amount("Paid ₹2,000 to Zomato"), 2000.0)
        self.assertEqual(extract_amount("Sent 500/- to friend"), 500.0)
        self.assertEqual(extract_amount("Rs 0 bonus"), 0.0)
        self.assertEqual(extract_amount("No money here"), 0.0)

    def test_extract_tx_type_tricky_cases(self):
        self.assertEqual(extract_tx_type("Rs 1000 debited for Credit Card bill payment"), "debit")
        self.assertEqual(extract_tx_type("Payment of Rs 899 to Airtel received by merchant"), "debit")
        self.assertEqual(extract_tx_type("Swiggy refund of Rs 320 credited to A/c XX1111"), "credit")
        self.assertEqual(extract_tx_type("Cashback of Rs 50 received in your Paytm wallet"), "credit")
        self.assertEqual(extract_tx_type("Hi Seeram, don't miss your EMI of Rs. 883 due tomorrow!"), "none")
        self.assertEqual(extract_tx_type("Dear Customer, your Branch EMI of Rs.883.0 is due on 2026-12-26."), "none")
        self.assertEqual(extract_tx_type("Your OTP is 123456 for login"), "none")

    def test_mask_sensitive_preserves_amounts(self):
        masked = mask_sensitive("Your OTP is 492817 for Rs. 1500.00 txn on A/c XX4821 card ending 9912.")
        self.assertIn("[OTP]", masked)
        self.assertIn("[ACCT]", masked)
        self.assertIn("1500.00", masked)
        self.assertNotIn("492817", masked)
        self.assertNotIn("4821", masked)
        self.assertNotIn("9912", masked)
        self.assertIn("AC [ACCT]", mask_sensitive("Received Rs.500.00 in your Kotak Bank AC 3478 from RAM"))


class TestDatabaseFeedbackAndBackend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db_path = backend_app.DB_PATH
        self.orig_admin_key = backend_app.ADMIN_KEY
        self.orig_model_path = backend_app.MODEL_PATH
        self.orig_meta_path = backend_app.META_PATH
        self.orig_model = backend_app.model
        self.orig_meta = backend_app.model_meta

        backend_app.DB_PATH = Path(self.tmp.name) / "test_sms.db"
        backend_app.MODEL_PATH = Path(self.tmp.name) / "test_model.joblib"
        backend_app.META_PATH = Path(self.tmp.name) / "test_meta.json"
        backend_app.ADMIN_KEY = "unit-test-secret"
        db.init_db(backend_app.DB_PATH)

    def tearDown(self):
        backend_app.DB_PATH = self.orig_db_path
        backend_app.ADMIN_KEY = self.orig_admin_key
        backend_app.MODEL_PATH = self.orig_model_path
        backend_app.META_PATH = self.orig_meta_path
        backend_app.model = self.orig_model
        backend_app.model_meta = self.orig_meta
        self.tmp.cleanup()

    def test_payment_vs_spam_vs_general_matrix(self):
        cases = [
            ("Rs. 620.00 debited from A/c XX4821 via UPI to Blinkit. If not you, call bank to block card.", "transaction", "debit", 620.0),
            ("Rs 1,000.00 debited from A/c XX1234 for Credit Card bill payment. UPI Ref 1122334455.", "transaction", "debit", 1000.0),
            ("Payment of Rs 899.00 to Airtel Broadband received by merchant. UPI Ref 778899.", "transaction", "debit", 899.0),
            ("Rs 3,500 withdrawn from ATM. Avl Bal Rs 9,100.00.", "transaction", "debit", 3500.0),
            ("INR 25,000.00 credited to your A/c XX9001 towards Salary. Avl Bal Rs 32,000.", "transaction", "credit", 25000.0),
            ("Flipkart refund of Rs 1,249.00 credited back to Card XX4321.", "transaction", "credit", 1249.0),
            ("Cashback of Rs 75.00 received in your Paytm wallet for recharge.", "transaction", "credit", 75.0),
            ("Your OTP is 492817 for login. Do not share with anyone.", "general", "none", 0.0),
            ("KYC completed successfully for your Savings A/c XX7712. No action required.", "general", "none", 0.0),
            ("Your Debit Card ending 3311 is blocked as requested. Visit branch for new card.", "general", "none", 0.0),
            ("Hey, are we meeting at college tomorrow at 10 AM?", "general", "none", 0.0),
            ("Your train ticket PNR 4123456789 is confirmed for Coach S4.", "general", "none", 0.0),
            ("Rs 8,000 credited! Click http://bit.ly/claim8k to withdraw your prize now!", "spam", "none", 0.0),
            ("Approve collect request and enter your UPI PIN to receive Rs 2,000 cashback.", "spam", "none", 0.0),
            ("URGENT: Electricity will be disconnected tonight. Pay fee via http://tinyurl.com/elec", "spam", "none", 0.0),
            ("Pending traffic challan Rs 1,500! Install eChallan.apk immediately.", "spam", "none", 0.0),
            ("Your parcel is held at customs duty. Pay Rs 1,200 fee at http://cutt.ly/fedex", "spam", "none", 0.0),
            ("Work from home and earn Rs 5000 per day! Join Telegram now.", "spam", "none", 0.0),
            ("Pre-approved loan Rs 4 Lakh zero documents! Click here to claim.", "spam", "none", 0.0),
            ("Share your OTP and CVV at http://bit.ly/verify-otp to stop Rs 25000 debit.", "spam", "none", 0.0),
        ]
        for text, expected_cat, expected_tx, expected_amt in cases:
            res = backend_app.predict(backend_app.SmsRequest(device_id="dev-1", sender="TEST", text=text))
            with self.subTest(text=text[:60]):
                self.assertEqual(res["category"], expected_cat, f"Got {res}")
                self.assertEqual(res["label"], "spam" if expected_cat == "spam" else "safe")
                self.assertEqual(res["tx_type"], expected_tx)
                self.assertEqual(res["amount"], expected_amt)
                self.assertGreaterEqual(res["event_id"], 1)

    def test_multi_device_feedback_and_retrain(self):
        # Device 1 & Device 2 send SMS
        r1 = backend_app.predict(backend_app.SmsRequest(device_id="phone-A", sender="VK-SCAM", text="Free mystery box waiting claim at bit.ly/box"))
        backend_app.predict(backend_app.SmsRequest(device_id="phone-B", sender="HDFC", text="Rs 500.00 debited from A/c XX1234 via UPI to Zomato"))

        # User feedback from phone-B & Admin label on phone-A
        fb1 = backend_app.submit_feedback(
            backend_app.FeedbackRequest(
                device_id="phone-B",
                sender="HDFC",
                text="Rs 500.00 debited from A/c XX1234 via UPI to Zomato",
                correct_category="transaction",
            )
        )
        self.assertEqual(fb1["status"], "saved")
        adm_fb = backend_app.admin_label_event(
            backend_app.AdminFeedbackRequest(event_id=r1["event_id"], correct_category="spam"),
            key="",
            x_admin_key="unit-test-secret",
        )
        self.assertEqual(adm_fb["status"], "updated")

        # Retrain using base 126 + 2 verified feedback rows
        retrain_res = backend_app.admin_retrain(key="", x_admin_key="unit-test-secret")
        self.assertEqual(retrain_res["status"], "retrained")
        self.assertEqual(retrain_res["feedback_rows_used"], 2)
        self.assertGreaterEqual(retrain_res["num_samples"], 127)

        # Stats check
        h = backend_app.health()
        self.assertEqual(h["unique_devices"], 2)
        self.assertEqual(h["total_sms"], 2)
        self.assertEqual(h["feedback_count"], 2)
        self.assertEqual(h["storage"], "sqlite")

    def test_blank_rejection_and_admin_auth(self):
        with self.assertRaises(HTTPException) as ctx:
            backend_app.predict(backend_app.SmsRequest(device_id="d", sender="s", text="   "))
        self.assertEqual(ctx.exception.status_code, 422)

        with self.assertRaises(HTTPException) as ctx2:
            backend_app.submit_feedback(backend_app.FeedbackRequest(device_id="d", sender="s", text="hi", correct_category="invalid"))
        self.assertEqual(ctx2.exception.status_code, 422)

        # Unconfigured ADMIN_KEY -> 503
        backend_app.ADMIN_KEY = ""
        self.assertEqual(backend_app.admin_dashboard(key="", x_admin_key=None).status_code, 503)

        # Configured -> login 200, wrong 401, valid header 200
        backend_app.ADMIN_KEY = "unit-test-secret"
        self.assertEqual(backend_app.admin_dashboard(key="", x_admin_key=None).status_code, 200)
        self.assertEqual(backend_app.admin_dashboard(key="wrong", x_admin_key=None).status_code, 401)
        ok_res = backend_app.admin_dashboard(key="", x_admin_key="unit-test-secret")
        self.assertEqual(ok_res.status_code, 200)
        self.assertIn("Retrain Model Now", ok_res.body.decode("utf-8"))

        # Formula sanitization check on CSV export helper
        self.assertEqual(backend_app._sanitize_csv_cell("=cmd|evil"), "'=cmd|evil")
        self.assertEqual(backend_app._sanitize_csv_cell("+1234"), "'+1234")


if __name__ == "__main__":
    unittest.main(verbosity=2)
