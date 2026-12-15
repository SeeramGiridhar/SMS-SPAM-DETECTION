# SMS Guard — Transaction Tracker & Spam Detection System

An end-to-end Android + Machine Learning project for **transaction SMS tracking**, **spam detection**, **privacy-safe dataset export**, and **real-time ML inference** with an **Admin Dashboard**.

---

## Architecture
1. **Android App (`android-app/`, Kotlin + Material 3 XML):**
   - Reads inbox SMS (`READ_SMS`) and listens to incoming SMS in real time (`RECEIVE_SMS` `BroadcastReceiver`).
   - Categorizes messages into **Transactions** (`CREDIT` / `DEBIT` + extracted ₹ amount), **Spam** (scam keywords & suspicious links), and **General**.
   - **Privacy Masking (Default ON):** Masks OTP codes (`[OTP]`) and bank account digits (`[ACCT]`) before display, CSV export, or API calls.
   - **CSV Export:** Exports labeled SMS dataset (`sms_guard_dataset.csv`) for ML model training.
   - **Auto-Update Check:** Automatically checks GitHub Releases on launch and prompts for 1-tap APK download when a newer version is published.
2. **ML Backend & Admin Dashboard (`ml-backend/`, Python + FastAPI + scikit-learn):**
   - `TF-IDF` + `LogisticRegression` spam detection pipeline (`train_model.py`).
   - `POST /predict` — Classifies incoming SMS as `spam` or `safe` with probability score and logs predictions to `received_sms_log.csv`.
   - `GET /health` — Health check endpoint.
   - `GET /admin` — Password-protected Admin Dashboard (`ADMIN_KEY`) showing unique devices, total/spam/safe counts, recent predictions, and CSV download (`/admin/download`).
3. **CI/CD (`.github/workflows/build-apk.yml`):**
   - Automatically builds `app-debug.apk` on every push to `main` and publishes a versioned GitHub Release (`v1.0.<run_number>`).

---

## Installation (Android)
1. Download the latest `app-debug.apk` from [GitHub Releases](https://github.com/SeeramGiridhar/SMS-SPAM-DETECTION/releases).
2. Install on your Android device (if Play Protect prompts for sideloaded debug APK, tap **More details -> Install anyway**).
3. On Android 13+: **Settings -> Apps -> SMS Guard -> 3 dots -> Allow restricted settings**, then grant SMS permissions.
4. For background detection on Realme/ColorOS: **App Info -> Battery Usage -> Allow Background Activity**.

---

## Deploying ML Backend (Hugging Face Spaces - Docker)
1. Create a **Docker (Blank)** Space on Hugging Face.
2. Upload `Dockerfile`, `requirements.txt`, `app.py`, and `train_model.py` from `ml-backend/`.
3. Add a Space Secret: `ADMIN_KEY` = your admin password.
4. Once **Running**, paste your Space URL (`https://<user>-<space>.hf.space`) into the **ML API URL** field in the Android app and tap **Save**.
5. Open `<space-url>/admin` in a browser to view the Admin Dashboard.

---

## Retraining the ML Model
1. Tap **Export CSV** in the Android app to save `sms_guard_dataset.csv` (or download `received_sms_log.csv` from `/admin`).
2. Run:
   ```bash
   cd ml-backend
   python train_model.py sms_guard_dataset.csv
   ```
