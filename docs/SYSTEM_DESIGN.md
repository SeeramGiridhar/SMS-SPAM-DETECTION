# SMS Guard — System Design & Architecture

## 1. High-Level Architecture

```mermaid
flowchart LR
    SMS["Incoming / Inbox SMS"] --> RX["SmsReceiver / SmsReader (Kotlin)"]
    RX --> MASK["Privacy Masker ([OTP], [ACCT])"]
    MASK --> CLF["SmsClassifier (On-device Rules)"]
    CLF --> UI["MainActivity + SmsAdapter (Material 3)"]
    UI --> SEARCH["300ms Debounced Search + Filters"]
    UI --> DETAIL["Detail Dialog (Copy / Inspect)"]
    UI --> CSV["Sanitized CSV Export"]

    RX -->|"POST /predict (masked)"| API["FastAPI Backend (Render Docker)"]
    RX -->|"Offline / failure"| Q["SmsSyncQueue (SharedPreferences, max 100)"]
    Q -->|"Auto-flush on launch / next online SMS"| API

    API --> ML["3-Class Hybrid Pipeline (TF-IDF word+char + LogReg)"]
    API --> LOG["Thread-Safe CSV Log (Formula-Sanitized)"]
    API --> ADMIN["Admin Dashboard (/admin + ADMIN_KEY)"]

    GHA["GitHub Actions (build-apk.yml)"] -->|"v1.0.<run_number>"| REL["GitHub Releases (app-debug.apk)"]
    REL -->|"Auto-check on launch (isNewerVersion)"| UI
```

## 2. Classification Algorithm (Payments vs Spam vs General)

Both the **Android on-device engine** (`SmsClassifier.kt`) and the **Python backend** (`sms_rules.py` + `train_model.py`) follow a 3-stage hybrid decision order so payments and scams are never mixed up:

| Priority | Stage | Purpose | Examples |
| :--- | :--- | :--- | :--- |
| **1** | **High-precision Scam Override** | Blocks scams even when they mention `Rs.`, `UPI`, or `credited` | `"Enter UPI PIN to receive Rs 2000"`, `"Rs 8000 credited click bit.ly/claim"`, `"eChallan.apk"`, `"Electricity disconnected tonight"` |
| **2** | **Bank/Payment Verification** | Protects genuine debits/credits containing words like `"blocked"` or `"credit card"` | `"Rs 620 debited via UPI. If not you, block card"`, `"Rs 1000 debited for Credit Card bill"`, `"Payment received by merchant"`, `"Flipkart refund credited"` |
| **3** | **3-Class ML Model** | Handles ambiguous wording via `word (1,2)` + `char_wb (3,5)` TF-IDF + `LogisticRegression` | Catches obfuscated words (`k.y.c`, `bit.ly`), soft spam, and unknown templates |

### Debit vs Credit Disambiguation Rules
- **Strong Debit verbs:** `debited`, `withdrawn`, `spent`, `deducted`, `charged`, `auto-debit`, `sent to`, `paid to`, `purchase of`, `emi of`, `bill payment`.
- **Strong Credit verbs:** `credited`, `deposited`, `refund`, `cashback`, `reversed`, `salary credited`, `received Rs/INR/₹`, `received in your`, `received from`.
- **Conflict resolution:** If both appear, whichever strong verb appears **earlier** in the SMS wins (e.g., `"Rs 1000 debited for Credit Card bill"` → `DEBIT`). Generic `"received by"` (merchant confirmation) never flips a payment to `CREDIT`.

### Privacy Masking Guarantee
- Masks account/card last digits as `[ACCT]` and OTP codes as `[OTP]`.
- Currency amounts (`Rs. 1500.00`, `INR 2,000`, `₹450`) are **preserved** even when an OTP SMS contains a transaction amount.

## 3. ML Training & Verified Evaluation (`train_model.py`)

- **Dataset:** 126 balanced, non-duplicate Indian SMS examples (`42 spam`, `42 transaction` [21 debit + 21 credit], `42 general` including hard negatives).
- **Leakage prevention:** Stratified `80/20` train/test split happens **before** fitting TF-IDF vectorizers or classifiers.
- **Model comparison (5-fold Stratified CV on training split):**

| Candidate Model | CV Macro-F1 (mean) | Std |
| :--- | :---: | :---: |
| **`logreg` (selected)** | **0.9481** | 0.0463 |
| `calibrated_linsvc` | 0.9380 | 0.0506 |
| `complement_nb` | 0.9167 | 0.0523 |

- **Held-out test set (26 unseen samples):** Accuracy `0.9231`, Macro-F1 `0.9213`.
- **Confusion matrix (`['general', 'spam', 'transaction']`):** `[[7, 1, 0], [1, 8, 0], [0, 0, 9]]` (`transaction`: 9/9 = 100%).
- **Tricky unseen slice check:** `8/8` passed.
- **Backend unit test suite (`test_backend.py`):** `6/6` test methods passed (including 20/20 hybrid payment-vs-spam matrix cases).

## 4. API Contract

- `GET /` — HTML status page with model metrics & links to `/docs`, `/health`, `/admin`.
- `GET /health` — JSON health check (`status`, `model_loaded`, `version`, `selected_model`, `classes`, `num_samples`, `cv_macro_f1`, `test_macro_f1`).
- `POST /predict` — Input `{device_id, sender, text}`. Returns backwards-compatible `label` (`spam`/`safe`) and `spam_probability`, plus `category`, `confidence`, `tx_type`, `amount`, `reason`, and `probabilities`.
- `GET /admin` — Protected dashboard (`ADMIN_KEY` via `?key=` or `X-Admin-Key` header) with KPI cards, debounced search, category filters, and active devices.
- `GET /admin/download` — Protected CSV download.

## 5. Security Controls
- No hardcoded `ADMIN_KEY` fallback (returns HTTP `503` when unset).
- Constant-time key verification via `hmac.compare_digest`.
- CSV formula injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`) in both backend and Android export.
- Thread-safe CSV logging (`threading.Lock`) and strict Pydantic length bounds (`text`: 1..2000 chars).
- On-device OTP/account masking enabled by default before display, export, or API sync.

## 6. UI/UX & Engineering Checklist

| Item | Status |
| :--- | :--- |
| Consistent Material 3 color tokens (`res/values/colors.xml`) | Implemented |
| Rounded pill badges & left category accent bar per SMS card | Implemented |
| Active vs inactive filter pill states with live counts | Implemented |
| Quick-jump KPI cards (Credit, Debit, Spam) | Implemented |
| Scrollable filter bar (no horizontal overflow on 360dp phones) | Implemented |
| 300ms debounced search bar + Clear button (App & Admin) | Implemented |
| Background inbox load with progress indicator & `onResume` refresh | Implemented |
| Empty state + Grant Permission CTA | Implemented |
| Collapsible Settings panel with URL validation + Live API Test | Implemented |
| Offline queue banner (`pendingCount`) & auto-flush | Implemented |
| SMS Detail Dialog with full selectable text & Copy button | Implemented |
| App launcher icon set to GitHub profile photo (`app_logo.png`) | Implemented |
| Root `/` status page & responsive mobile Admin Dashboard | Implemented |
