# SMS Guard — System Design & Architecture

## Overview
SMS Guard combines an **offline-first Android app** (Kotlin + Material 3) with a **cloud ML backend** (FastAPI + scikit-learn on Render) and **automated APK releases** (GitHub Actions).

## Architecture Diagram

```mermaid
flowchart LR
    SMS[Incoming / Inbox SMS] --> APP[Android App: SmsClassifier]
    APP --> UI[UI: Credit / Debit / Spam Cards]
    APP --> MASK[Privacy Masking: OTP & Account]
    MASK --> Q[Offline Queue: SmsSyncQueue]
    Q -->|Online POST /predict| API[Render FastAPI Backend]
    API --> ML[TF-IDF + LogisticRegression]
    ML --> LOG[Sanitized CSV Log]
    LOG --> ADMIN[Admin Dashboard /admin]
    GH[GitHub Actions CI/CD] -->|Build & Release APK| REL[GitHub Releases]
    REL -->|Auto Update Check| APP
```

## Components
1. **On-Device Classifier (`SmsClassifier.kt`)**
   - Masks OTPs (`[OTP]`) and account numbers (`[ACCT]`) before display, export, or sync.
   - Separates real bank/UPI payment alerts (`CREDIT`/`DEBIT` + bank signals) from spam/phishing scams.
2. **Offline Sync Queue (`SmsSyncQueue.kt`)**
   - Stores unsent SMS payloads in `SharedPreferences` (max 100 items) when offline.
   - Automatically retries `POST /predict` on app launch and after successful sends.
3. **ML Backend (`ml-backend/app.py`, `ml-backend/train_model.py`)**
   - `GET /` — Service status and endpoint links.
   - `GET /health` — Health check.
   - `POST /predict` — Returns `label` (`spam`/`safe`) and `spam_probability`, logs sanitized CSV rows.
   - `GET /admin` & `GET /admin/download` — Protected by `ADMIN_KEY` env variable using `hmac.compare_digest`.
4. **CI/CD (`.github/workflows/build-apk.yml`)**
   - Builds signed `app-debug.apk` with increasing `VERSION_CODE` (`github.run_number`) on every push to `main`.
