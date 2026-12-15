# SMS Guard (Realme 9 SE + Spam Detection ML)

## 1. Build & Download APK on Your Phone (No Android Studio Needed)
1. Create a new GitHub repository (e.g. `sms-guard`) and push this folder to `main`.
2. Open the **Actions** tab in your GitHub repo -> wait ~2–3 minutes for **Build Android APK** to finish.
3. Download the `sms-guard-debug-apk` artifact, extract `app-debug.apk`, and transfer/download it to your **Realme 9 SE**.
4. Install `app-debug.apk`:
   - On Android 13+, if SMS permission is blocked for sideloaded apps: open **Settings -> Apps -> SMS Guard -> 3 dots (top-right) -> Allow restricted settings**, then grant SMS permissions.
   - To keep background SMS detection active on Realme UI: **App Info -> Battery Usage -> Allow Background Activity**.

## 2. Run & Host the Python Spam Detection API
### Local test:
```bash
cd ml-backend
pip install -r requirements.txt
python train_model.py
uvicorn app:app --host 0.0.0.0 --port 8000
```
### Retrain with your exported phone dataset:
1. Tap **Export CSV** in the app and transfer `sms_guard_dataset.csv` to `ml-backend/`.
2. Run: `python train_model.py sms_guard_dataset.csv`

### 24/7 Live Hosting (Hugging Face Spaces — Recommended Free Tier):
- Create a new Space on **huggingface.co/spaces** -> SDK: **Docker** -> **Blank**.
- Upload/push the contents of `ml-backend/` (`Dockerfile`, `requirements.txt`, `app.py`, `train_model.py`).
- Hugging Face automatically builds the Docker container and exposes it on port `7860` (`https://<username>-<space-name>.hf.space`).
- Paste your Space URL into the **ML API URL** box inside the SMS Guard app and tap **Save**.
