# SMS Guard — Transaction Tracker & Spam Detection System

An end-to-end Android + Machine Learning project for **payment/transaction SMS tracking**, **spam & phishing detection**, **privacy-safe dataset export**, **offline-first sync queueing**, and **real-time ML inference** with an **Admin Dashboard**.

> See [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) for the full architecture diagram, algorithm decision matrix, evaluation metrics, API contract, and security controls.

---

## Live Backend (Render)
- **Base Status Page:** `https://sms-spam-detection-h4ho.onrender.com/`
- **Health Check:** `https://sms-spam-detection-h4ho.onrender.com/health`
- **API Docs (Swagger):** `https://sms-spam-detection-h4ho.onrender.com/docs`
- **Admin Dashboard:** `https://sms-spam-detection-h4ho.onrender.com/admin` *(requires `ADMIN_KEY` env var on Render)*

---

## Key Features
1. **Android App (`android-app/`, Kotlin + Material 3 XML):**
   - Hybrid-aligned **Payment vs Spam vs Safe** classifier (`SmsClassifier.kt`) with Debit/Credit disambiguation, payment channel detection (`UPI`, `GPay`, `PhonePe`, `Paytm`, `ATM`, `Card`, `Refund`, `Cashback`, `Salary`), and Indian scam detection (`UPI collect scam`, `fake KYC/loan/job/challan/.apk`, shortened URLs).
   - **Privacy Masking (Default ON):** Masks OTP codes (`[OTP]`) and account/card digits (`[ACCT]`) while preserving currency amounts.
   - **Offline Sync Queue (`SmsSyncQueue.kt`):** Queues failed `POST /predict` requests locally (max 100) and automatically retries on launch or next online SMS.
   - **Polished Material 3 UI/UX:** Quick-jump KPI cards (`CREDIT`, `DEBIT`, `SPAM`), 300ms debounced search bar, scrollable filter pills with live counts & active highlight, collapsible Settings card with API health test (`Connected • latency`), rounded pill badges, category accent bars, empty/permission states, background inbox loading, and tap-to-inspect Detail Dialog with Copy button.
   - **Auto-Update Check:** Checks GitHub Releases on launch using numeric version comparison (`isNewerVersion()`).
   - **Formula-Safe CSV Export:** Exports sanitized `sms_guard_dataset.csv` for retraining.
2. **ML Backend & Admin Dashboard (`ml-backend/`, Python + FastAPI + scikit-learn):**
   - 3-class `word (1,2) + char_wb (3,5)` TF-IDF + `LogisticRegression` pipeline (`train_model.py`, 126 balanced samples, CV macro-F1 `0.9481`, held-out test accuracy `0.9231`, 9/9 transactions correct) fused with deterministic rules (`sms_rules.py`).
   - `POST /predict` — Backwards-compatible `label` & `spam_probability` plus `category`, `tx_type`, `amount`, `reason`, `confidence`, and `probabilities`. Thread-safe CSV logging with formula sanitization.
   - `GET /admin` — Responsive dashboard protected by `hmac.compare_digest` (`ADMIN_KEY` via `?key=` or `X-Admin-Key`), with KPI cards, 300ms debounced search, category filters, and CSV download (`/admin/download`).
3. **CI/CD (`.github/workflows/build-apk.yml`):**
   - Automatically builds `app-debug.apk` on pushes to `main` and publishes versioned GitHub Releases (`v1.0.<run_number>`).

---

## Installation (Android)
1. Download the latest `app-debug.apk` from [GitHub Releases](https://github.com/SeeramGiridhar/SMS-SPAM-DETECTION/releases).
2. Install on your Android device (if Play Protect prompts for sideloaded debug APK, tap **More details → Install anyway**).
3. Grant `READ_SMS` and `RECEIVE_SMS` permissions (on Android 13+: **App Info → 3 dots → Allow restricted settings** if needed).
4. Tap **Settings** in the app, paste `https://sms-spam-detection-h4ho.onrender.com`, tap **Save**, and tap **Test** to verify live connection.

---

## Local Verification & Retraining
```bash
cd ml-backend
python train_model.py                         # Train, CV compare, evaluate & save model + model_meta.json
python train_model.py sms_guard_dataset.csv   # Retrain on exported dataset CSV
python test_backend.py                        # Run unit + payment-vs-spam matrix tests
```
