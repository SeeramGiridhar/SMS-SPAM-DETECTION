"""Train, cross-validate, compare, and evaluate the SMS Guard 3-class ML model.

Classes:
  - spam        : Phishing, scams, lottery/prize lures, fake KYC/loan/job/challan/UPI-PIN traps
  - transaction : Genuine bank/UPI debit, credit, refund, cashback, salary, ATM, bill payment SMS
  - general     : Legitimate OTPs, bank notices (non-txn), delivery, travel, college/personal SMS

Follows strict featurization ordering: stratified train/test split happens BEFORE fitting
any TF-IDF vectorizer or classifier pipeline.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

# 126 balanced, non-duplicate Indian SMS examples (42 spam, 42 transaction, 42 general)
# Includes hard negatives so the model accurately separates genuine payments/bank alerts from scams.
SAMPLE_DATA: list[tuple[str, str]] = [
    # --- TRANSACTION: DEBIT (21) ---
    ("Rs. 450.00 debited from A/c [ACCT] via UPI to Zomato on 15-Dec. UPI Ref 432198765432.", "transaction"),
    ("INR 1,299.00 spent on your Credit Card [ACCT] at Amazon India. Avl limit Rs 48,701.", "transaction"),
    ("Rs 2,500 withdrawn from ATM at Hyderabad. Avl Bal Rs 8,450.00. If not you, call 18001234.", "transaction"),
    ("UPI payment of Rs 199.00 to Jio Prepaid successful. Ref No 987654321012.", "transaction"),
    ("Dear customer, A/c [ACCT] is debited by Rs. 750.00 for IMPS transfer. Avl Bal Rs 12,100.", "transaction"),
    ("You have paid Rs 320.00 to Swiggy using PhonePe. Transaction ID T2412151020.", "transaction"),
    ("Sent Rs. 1,500.00 from HDFC Bank A/c [ACCT] to RAVI KUMAR via GPay UPI.", "transaction"),
    ("Rs. 8,500.00 auto-debited from A/c [ACCT] towards your EMI payment on 05-Dec.", "transaction"),
    ("Your card [ACCT] was charged Rs 649.00 for Netflix subscription. Avl Bal Rs 9,200.", "transaction"),
    ("Rs 1,000.00 debited from A/c [ACCT] for Credit Card bill payment. Ref 5566778899.", "transaction"),
    ("Alert: INR 2,150.00 paid to IRCTC Ticketing via Paytm UPI. UPI Ref 112233445566.", "transaction"),
    ("Rs. 380.00 deducted from your account [ACCT] at HPCL Petrol Pump via POS.", "transaction"),
    ("Dear User, payment of Rs 899.00 to Airtel Broadband received by merchant. UPI Ref 778899.", "transaction"),
    ("Rs 4,200.00 debited via NEFT from A/c [ACCT] to St Peters College Fees. Avl Bal Rs 15,000.", "transaction"),
    ("Amount of Rs 120.00 debited from A/c [ACCT] via UPI. If not done by you, report to bank to block card.", "transaction"),
    ("Purchase of Rs 1,850.00 on Debit Card [ACCT] at Flipkart. Avl Bal Rs 6,340.50.", "transaction"),
    ("Rs. 950.00 paid towards Electricity Bill (TSSPDCL) from A/c [ACCT]. Txn successful.", "transaction"),
    ("INR 500.00 transferred from A/c [ACCT] to friend via BHIM UPI. Bal Rs 3,400.", "transaction"),
    ("Rs 299.00 auto-debit for Spotify plan processed on Card [ACCT].", "transaction"),
    ("Your SBI A/c [ACCT] has been debited with Rs. 60.00 for metro recharge via UPI.", "transaction"),
    ("Rs 145.00 spent at Apollo Pharmacy using Debit Card [ACCT]. Not you? Call bank immediately.", "transaction"),
    # --- TRANSACTION: CREDIT (21) ---
    ("INR 25,000.00 credited to your A/c [ACCT] towards Salary on 01-Dec. Avl Bal Rs 32,400.", "transaction"),
    ("Rs. 500.00 credited to A/c [ACCT] via UPI from KIRAN. UPI Ref 445566778899.", "transaction"),
    ("Swiggy refund of Rs 320.00 has been credited to your account [ACCT].", "transaction"),
    ("Cashback of Rs 50.00 received in your Paytm wallet for mobile recharge.", "transaction"),
    ("Dear customer, Rs. 1,200.00 deposited in your A/c [ACCT] at Banjara Hills branch.", "transaction"),
    ("Your Amazon refund of INR 1,499.00 has been processed to Card [ACCT].", "transaction"),
    ("ATM reversal: Rs 2,000.00 credited back to A/c [ACCT] for failed txn on 12-Dec.", "transaction"),
    ("Received Rs 750.00 in your HDFC A/c [ACCT] from SURESH via GPay UPI.", "transaction"),
    ("NEFT credit: INR 15,000.00 credited to A/c [ACCT] on 10-Dec. UTR SBIN0012345.", "transaction"),
    ("Myntra refund of Rs 899.00 credited to your original payment method. Ref 998811.", "transaction"),
    ("FD interest of Rs 1,125.00 has been credited to your Savings A/c [ACCT].", "transaction"),
    ("IMPS credit alert: Rs 3,500.00 received in A/c [ACCT] from ANITA.", "transaction"),
    ("Rs 100.00 cashback credited to your A/c [ACCT] for UPI bill payment offer.", "transaction"),
    ("Scholarship amount INR 18,000.00 credited to A/c [ACCT] via DBT transfer.", "transaction"),
    ("Rs. 250.00 reversed to A/c [ACCT] for cancelled UPI payment. Avl Bal Rs 4,900.", "transaction"),
    ("PhonePe: You received Rs 400.00 from RAHUL into your bank account [ACCT].", "transaction"),
    ("Dear Customer, Rs 5,000.00 credited to A/c [ACCT]. Avl Bal Rs 11,500.00.", "transaction"),
    ("Refund of Rs 650.00 from Flipkart order has been credited to your bank A/c [ACCT].", "transaction"),
    ("INR 80.00 received in your wallet as merchant refund. Order ID ORD8821.", "transaction"),
    ("RTGS credit: Rs 50,000.00 deposited into A/c [ACCT]. Avl Bal Rs 62,100.", "transaction"),
    ("Cashback reward of Rs 25.00 credited to your ICICI A/c [ACCT] via UPI.", "transaction"),
    # --- GENERAL / SAFE NON-TRANSACTION (42) ---
    ("Your OTP is [OTP] for login. Do not share with anyone.", "general"),
    ("[OTP] is your verification code for NetBanking login. Valid for 10 mins. Never share OTP.", "general"),
    ("One time password for UPI registration is [OTP]. Bank never calls asking for OTP.", "general"),
    ("Dear customer, your security code is [OTP]. If not requested, ignore this message.", "general"),
    ("Use OTP [OTP] to confirm your Amazon order. Do not share it with delivery agent.", "general"),
    ("Your Aadhaar authentication OTP is [OTP]. Valid for 5 minutes.", "general"),
    ("Hey, are we meeting at college tomorrow at 10 AM?", "general"),
    ("Can you send me the notes for DBMS lecture before tonight?", "general"),
    ("Happy Birthday! Wishing you a great year ahead.", "general"),
    ("Call me once you reach the bus stop near Miyapur.", "general"),
    ("Class cancelled today due to lab maintenance. Check WhatsApp group.", "general"),
    ("Your Amazon order has been shipped and will arrive tomorrow by 9 PM.", "general"),
    ("Flipkart: Your package is out for delivery. Share delivery code only at doorstep.", "general"),
    ("Your train ticket PNR 4123456789 is confirmed for Coach S4 Berth 24.", "general"),
    ("IndiGo Alert: Flight 6E 512 is on time. Check-in counter closes 60 mins prior.", "general"),
    ("Reminder: Semester exam fee payment deadline is Friday 5 PM.", "general"),
    ("Your Jio plan expires in 3 days. Recharge via MyJio app for uninterrupted service.", "general"),
    ("Airtel Alert: You have consumed 90% of your daily 2GB high speed data.", "general"),
    ("Dear customer, your debit card ending [ACCT] has been blocked as requested. Contact bank branch.", "general"),
    ("KYC completed successfully for your Savings A/c [ACCT]. No further action required.", "general"),
    ("Urgent notice: Your college library book is due tomorrow. Please return to avoid fine.", "general"),
    ("Your monthly bank statement for A/c [ACCT] has been sent to your registered email.", "general"),
    ("Password changed successfully for your Google account. If not you, review account activity.", "general"),
    ("Appointment confirmed with Dr. Rao tomorrow at 11:30 AM at Apollo Clinic.", "general"),
    ("Avl Bal for A/c [ACCT] is Rs 14,230.50 as on 15-Dec. Thank you for banking with us.", "general"),
    ("Your credit card statement is generated. Total due Rs 4,500.00, Min due Rs 225.00.", "general"),
    ("Dear applicant, your interview is scheduled on 9 December at 10:30 AM.", "general"),
    ("Zomato: Your order from Paradise Biryani is being prepared and arrives in 25 mins.", "general"),
    ("Please bring your hall ticket and ID card for tomorrow's exam.", "general"),
    ("Mom: Don't forget to buy milk and vegetables on your way home.", "general"),
    ("Your cheque book request for A/c [ACCT] has been dispatched via Speed Post.", "general"),
    ("Loan application status update: Visit your nearest SBI branch for document verification.", "general"),
    ("Bank Holiday Reminder: Branches remain closed tomorrow on account of festival.", "general"),
    ("Your electricity bill for November is generated. View in official TSSPDCL app.", "general"),
    ("Dear student, lab internal marks have been uploaded to the college portal.", "general"),
    ("GitHub: New login detected from Chrome on Windows. Check security settings if not you.", "general"),
    ("Your Swiggy Instamart order has been delivered at your door.", "general"),
    ("Your mobile recharge plan is now active with unlimited calls for 28 days.", "general"),
    ("Your FASTag balance is low. Recharge via your bank app before highway travel.", "general"),
    ("Hello bro, I pushed the code to GitHub. Review when free.", "general"),
    ("Thank you for visiting Croma. Your invoice has been emailed to you.", "general"),
    ("System maintenance scheduled tonight from 2 AM to 4 AM for NetBanking.", "general"),
    # --- SPAM / FRAUD / PHISHING (42) ---
    ("Congratulations! You won Rs 50,000 cash prize. Click http://bit.ly/winnow to claim now!", "spam"),
    ("URGENT: Your bank KYC is suspended. Verify your account immediately at http://tinyurl.com/kyc", "spam"),
    ("Instant loan approved up to 5 Lakhs! Zero documents. Click here to claim.", "spam"),
    ("You are selected as lucky winner for free gift voucher worth Rs 10,000. Claim now!", "spam"),
    ("Account blocked! Update PAN/KYC today via http://bit.ly/pan-fix to avoid freeze.", "spam"),
    ("Win jackpot Rs 10 Lakh daily! Register free at http://bit.ly/jackpot99", "spam"),
    ("Claim your free iPhone 15 reward now before it expires! Click http://tinyurl.com/free15", "spam"),
    ("Dear user, your electricity will be disconnected tonight at 9:30 PM. Call officer immediately.", "spam"),
    ("Work from home and earn Rs 5000 per day! Join Telegram now http://t.ly/job99.", "spam"),
    ("Pre-approved personal loan of 3 Lakh with 0% interest. Click here to apply fast.", "spam"),
    ("Exclusive lottery winner! Send Rs 500 processing fee to claim prize money.", "spam"),
    ("Alert: Your UPI wallet is suspended. Verify OTP at http://bit.ly/upi-verify", "spam"),
    ("Rs 5,000 credited to your bonus wallet! Click http://cutt.ly/claim5k to withdraw now.", "spam"),
    ("Approve collect request and enter your UPI PIN to receive Rs 2,000 cashback reward.", "spam"),
    ("Your parcel is held at customs duty. Pay Rs 1,200 fee at http://tinyurl.com/fedex-pay.", "spam"),
    ("Pending traffic challan Rs 1,500! Download eChallan.apk immediately to avoid court notice.", "spam"),
    ("Double your money in 7 days! Guaranteed return crypto tips. Message us on WhatsApp.", "spam"),
    ("FREE Rs 2000 recharge offer! Forward and click http://rb.gy/free-rech now.", "spam"),
    ("Part time job: Like YouTube videos and earn Rs 3000 daily! Join Telegram link.", "spam"),
    ("SBI Reward points worth Rs 9,850 expiring today! Redeem at http://bit.ly/sbi-pts.", "spam"),
    ("Your SIM card will be blocked in 24 hours. Complete KYC update at http://is.gd/simkyc.", "spam"),
    ("HDFC Alert: Your NetBanking is deactivated. Update PAN immediately at http://tinyurl.com/hdfc99.", "spam"),
    ("Lucky draw winner! Your mobile number won a new car. Pay registration fee to claim.", "spam"),
    ("Netflix membership expired! Update payment card now at http://shorturl.at/netf-pay.", "spam"),
    ("Zero CIBIL score? Instant cash loan Rs 2 Lakh in 5 mins! Click http://bit.ly/cashnow.", "spam"),
    ("Verify your OTP and CVV at this link to cancel unauthorized Rs 49,999 transaction.", "spam"),
    ("Bumper prize Rs 25 Lakh! Call lottery agent now to release your winning cheque.", "spam"),
    ("Your credit card limit upgraded to Rs 3 Lakh! Share OTP with executive or click link.", "spam"),
    ("FREE casino bonus Rs 5000 on signup! Win real cash daily at http://bit.ly/betwin.", "spam"),
    ("Income Tax refund Rs 14,320 approved! Click http://tinyurl.com/it-ref to submit bank details.", "spam"),
    ("Your WhatsApp account will be suspended today. Verify code at http://bit.ly/wa-check.", "spam"),
    ("Earn Rs 8,000 daily from stock tip group! Guaranteed profit, join WhatsApp now.", "spam"),
    ("Dear customer, water connection will be disconnected tonight. Update bill via bit.ly/wtrbill.", "spam"),
    ("Rs 1,999 cashback waiting! Scan QR and enter UPI PIN to receive money immediately.", "spam"),
    ("Congratulations! Free gift hamper reserved for you. Pay Rs 199 delivery fee to claim.", "spam"),
    ("Urgent: Bank account frozen! Verify your account PAN & Aadhaar at http://tinyurl.com/unfreeze.", "spam"),
    ("Apply instant credit card zero fee! Pre-approved Rs 1 Lakh. Click http://rb.gy/cc-fast.", "spam"),
    ("Get guaranteed 30% monthly return on crypto investment! Zero risk, click here.", "spam"),
    ("You have a courier waiting. Update address and pay Rs 45 fee at http://cutt.ly/post-fee.", "spam"),
    ("URGENT: Install KYCUpdate.apk now or your debit card will be blocked permanently.", "spam"),
    ("Winner alert! Free voucher Rs 5,000 unlocked for your number. Claim now!", "spam"),
    ("Work from home typing job! Earn Rs 1500/hr daily. No experience, join Telegram.", "spam"),
]


def _build_vectorizer() -> FeatureUnion:
    """Word n-grams capture phrases ('if not you', 'enter upi pin'); char_wb catches obfuscation ('k.y.c', 'bit.ly')."""
    return FeatureUnion([
        (
            "word",
            TfidfVectorizer(
                ngram_range=(1, 2),
                lowercase=True,
                sublinear_tf=True,
                min_df=1,
            ),
        ),
        (
            "char",
            TfidfVectorizer(
                analyzer="char_wb",
                ngram_range=(3, 5),
                lowercase=True,
                sublinear_tf=True,
                min_df=2,
            ),
        ),
    ])


def _candidate_pipelines() -> dict[str, Pipeline]:
    return {
        "logreg": Pipeline([
            ("features", _build_vectorizer()),
            ("clf", LogisticRegression(C=4.0, max_iter=1000, class_weight="balanced", random_state=42)),
        ]),
        "complement_nb": Pipeline([
            ("features", _build_vectorizer()),
            ("clf", ComplementNB(alpha=0.35)),
        ]),
        "calibrated_linsvc": Pipeline([
            ("features", _build_vectorizer()),
            (
                "clf",
                CalibratedClassifierCV(
                    LinearSVC(C=1.0, class_weight="balanced", random_state=42),
                    cv=3,
                ),
            ),
        ]),
    }


def _normalize_label(raw: object) -> str | None:
    s = str(raw).strip().lower()
    if s == "spam":
        return "spam"
    if s in ("transaction", "tx", "payment"):
        return "transaction"
    if s in ("general", "safe", "ham"):
        return "general"
    return None


def _load_dataset(csv_path: str | None) -> tuple[list[str], list[str], str]:
    if csv_path and Path(csv_path).exists():
        df = pd.read_csv(csv_path)
        col = "category" if "category" in df.columns else ("label" if "label" in df.columns else None)
        if col is None or "text" not in df.columns:
            raise ValueError("CSV must contain 'text' and either 'category' or 'label' columns")

        before = len(df)
        df = df.dropna(subset=["text", col]).copy()
        df["text"] = df["text"].astype(str).str.strip()
        df["y"] = df[col].apply(_normalize_label)
        df = df[(df["text"].str.len() > 0) & (df["y"].notna())].drop_duplicates(subset=["text", "y"])
        dropped = before - len(df)
        if dropped > 0:
            print(f"Cleaned CSV: kept {len(df)} valid unique rows (dropped {dropped} null/empty/invalid/duplicate rows)")
        if len(df) < 10:
            raise ValueError(f"Not enough valid rows in {csv_path} ({len(df)} found)")
        return df["text"].tolist(), df["y"].tolist(), f"csv:{Path(csv_path).name}"

    texts = [t for t, _ in SAMPLE_DATA]
    labels = [l for _, l in SAMPLE_DATA]
    return texts, labels, "builtin_indian_sms_v2"


def _run_slice_checks(pipeline: Pipeline) -> dict[str, object]:
    """Slice-based sanity check on tricky payment-vs-spam boundary cases (unseen by SAMPLE_DATA)."""
    tricky_cases = [
        ("Rs. 620.00 debited from A/c XX4821 via UPI to Blinkit. If not you, call bank to block.", "transaction"),
        ("INR 4,500.00 credited to A/c XX9012 towards refund from MakeMyTrip.", "transaction"),
        ("Your Debit Card ending 3311 is blocked as requested by you. Visit branch for new card.", "general"),
        ("KYC update completed for A/c XX7712. Thank you for banking with us.", "general"),
        ("Rs 8,000 credited! Enter UPI PIN to receive cash prize at http://bit.ly/claim8k", "spam"),
        ("URGENT: Electricity disconnected tonight! Pay fee via http://tinyurl.com/elec-pay", "spam"),
        ("Pre-approved loan Rs 4 Lakh zero documents! Click here to apply now.", "spam"),
        ("Your OTP is 492817 for Paytm login. Never share it with anyone.", "general"),
    ]
    preds = pipeline.predict([t for t, _ in tricky_cases])
    passed = 0
    failures = []
    for (text, expected), pred in zip(tricky_cases, preds):
        if pred == expected:
            passed += 1
        else:
            failures.append({"text": text[:65], "expected": expected, "predicted": pred})
    return {"passed": passed, "total": len(tricky_cases), "failures": failures}


def train(
    csv_path: str | None = None,
    out_path: str = "spam_model.joblib",
    meta_path: str | None = None,
    extra_samples: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    texts, labels, source = _load_dataset(csv_path)
    extra_added = 0
    if extra_samples:
        seen = {(t.strip().lower(), l) for t, l in zip(texts, labels)}
        for t, l in extra_samples:
            norm_l = _normalize_label(l)
            cleaned_t = (t or "").strip()
            if norm_l and cleaned_t and (cleaned_t.lower(), norm_l) not in seen:
                seen.add((cleaned_t.lower(), norm_l))
                texts.append(cleaned_t)
                labels.append(norm_l)
                extra_added += 1
        if extra_added > 0:
            source = f"{source}+db_feedback({extra_added})"

    counts = pd.Series(labels).value_counts().sort_index().to_dict()
    min_class_count = min(counts.values())

    # Strict ordering: split BEFORE fitting any vectorizer/classifier
    if min_class_count >= 5 and len(texts) >= 25:
        X_train, X_test, y_train, y_test = train_test_split(
            texts, labels, test_size=0.2, stratify=labels, random_state=42
        )
        n_splits = min(5, min(pd.Series(y_train).value_counts()))
        cv = StratifiedKFold(n_splits=max(2, n_splits), shuffle=True, random_state=42)
    else:
        X_train, X_test, y_train, y_test = texts, texts, labels, labels
        cv = None

    candidates = _candidate_pipelines()
    cv_results: dict[str, float] = {}
    best_name = "logreg"
    best_score = -1.0

    for name, pipe in candidates.items():
        if cv is not None:
            scores = cross_val_score(pipe, X_train, y_train, cv=cv, scoring="f1_macro")
            mean_f1 = float(scores.mean())
            cv_results[name] = round(mean_f1, 4)
            print(f"CV [{name}] macro-F1 = {mean_f1:.4f} (std={scores.std():.4f})")
            if mean_f1 > best_score:
                best_score = mean_f1
                best_name = name
        else:
            cv_results[name] = 0.0

    # Evaluate winner on untouched held-out test set
    winner = candidates[best_name]
    winner.fit(X_train, y_train)
    y_pred = winner.predict(X_test)
    class_order = sorted(set(labels))
    test_acc = float(accuracy_score(y_test, y_pred))
    test_f1 = float(f1_score(y_test, y_pred, average="macro"))
    cm = confusion_matrix(y_test, y_pred, labels=class_order).tolist()
    report = classification_report(y_test, y_pred, labels=class_order, zero_division=0, output_dict=True)

    print(f"\nSelected model: {best_name} | Test accuracy={test_acc:.4f} | Test macro-F1={test_f1:.4f}")
    print(f"Classes: {class_order}")
    print(f"Confusion matrix (rows=true, cols=pred): {cm}")

    slice_check = _run_slice_checks(winner)
    print(f"Slice sanity check (held-out model): {slice_check['passed']}/{slice_check['total']} passed")
    if slice_check["failures"]:
        print(f"Slice failures: {slice_check['failures']}")

    # Retrain selected pipeline on full dataset for production serving
    final_model = _candidate_pipelines()[best_name]
    final_model.fit(texts, labels)
    joblib.dump(final_model, out_path)

    meta = {
        "version": "2.0.0",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_source": source,
        "num_samples": len(texts),
        "class_counts": counts,
        "classes": list(final_model.classes_),
        "selected_model": best_name,
        "cv_macro_f1": cv_results,
        "test_accuracy": round(test_acc, 4),
        "test_macro_f1": round(test_f1, 4),
        "confusion_matrix": {"labels": class_order, "matrix": cm},
        "per_class_f1": {c: round(float(report[c]["f1-score"]), 4) for c in class_order},
        "slice_check": slice_check,
    }

    target_meta = Path(meta_path) if meta_path else Path(out_path).with_name("model_meta.json")
    target_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Saved model to {out_path} and metadata to {target_meta} ({len(texts)} samples)")
    return meta


if __name__ == "__main__":
    csv_arg = sys.argv[1] if len(sys.argv) > 1 else None
    train(csv_arg)
