import csv
from datetime import datetime, timezone
from pathlib import Path
import joblib
from fastapi import FastAPI
from pydantic import BaseModel

from train_model import train

MODEL_PATH = Path(__file__).parent / "spam_model.joblib"
LOG_PATH = Path(__file__).parent / "received_sms_log.csv"

if not MODEL_PATH.exists():
    train(out_path=str(MODEL_PATH))

model = joblib.load(MODEL_PATH)
app = FastAPI(title="SMS Guard Spam Detection API")


class SmsRequest(BaseModel):
    sender: str = "Unknown"
    text: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/predict")
def predict(req: SmsRequest):
    probs = model.predict_proba([req.text])[0]
    classes = list(model.classes_)
    spam_idx = classes.index("spam")
    spam_prob = float(probs[spam_idx])
    label = "spam" if spam_prob >= 0.5 else "safe"

    file_exists = LOG_PATH.exists()
    with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "sender", "text", "label", "spam_prob"])
        writer.writerow([
            datetime.now(timezone.utc).isoformat(),
            req.sender,
            req.text,
            label,
            round(spam_prob, 4),
        ])

    return {
        "label": label,
        "spam_probability": round(spam_prob, 4),
    }
