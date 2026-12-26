import csv
import hmac
import html
import os
from datetime import datetime, timezone
from pathlib import Path
import joblib
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from train_model import train

MODEL_PATH = Path(__file__).parent / "spam_model.joblib"
LOG_PATH = Path(__file__).parent / "received_sms_log.csv"
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")


def _sanitize_csv_cell(value: str) -> str:
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value

if not MODEL_PATH.exists():
    train(out_path=str(MODEL_PATH))

model = joblib.load(MODEL_PATH)
app = FastAPI(title="SMS Guard Spam Detection API")


class SmsRequest(BaseModel):
    device_id: str = "unknown"
    sender: str = "Unknown"
    text: str


@app.get("/")
def root():
    return {
        "service": "SMS Guard Spam Detection API",
        "status": "running",
        "docs": "/docs",
        "health": "/health",
        "admin": "/admin",
    }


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
            writer.writerow(["timestamp", "device_id", "sender", "text", "label", "spam_prob"])
        writer.writerow([
            datetime.now(timezone.utc).isoformat(),
            _sanitize_csv_cell(req.device_id),
            _sanitize_csv_cell(req.sender),
            _sanitize_csv_cell(req.text),
            label,
            round(spam_prob, 4),
        ])

    return {
        "label": label,
        "spam_probability": round(spam_prob, 4),
    }


def _read_logs() -> list[dict[str, str]]:
    if not LOG_PATH.exists():
        return []
    with LOG_PATH.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(key: str = Query(default="")):
    if not ADMIN_KEY:
        return HTMLResponse("<h3>ADMIN_KEY environment variable is not configured.</h3>", status_code=503)
    if not hmac.compare_digest(key, ADMIN_KEY):
        return HTMLResponse(
            """
            <!doctype html>
            <html><head><title>SMS Guard Admin Login</title>
            <style>body{font-family:sans-serif;max-width:400px;margin:80px auto;padding:20px;}
            input,button{padding:10px;width:100%;margin-top:10px;box-sizing:border-box;}</style></head>
            <body><h2>SMS Guard Admin</h2>
            <form method="get" action="/admin">
              <input type="password" name="key" placeholder="Enter Admin Key" required />
              <button type="submit">Open Dashboard</button>
            </form></body></html>
            """,
            status_code=401 if key else 200,
        )

    rows = _read_logs()
    devices = sorted({r.get("device_id", "unknown") for r in rows})
    total = len(rows)
    spam_count = sum(1 for r in rows if r.get("label") == "spam")
    safe_count = total - spam_count

    recent_html = ""
    for r in reversed(rows[-50:]):
        recent_html += (
            "<tr>"
            f"<td>{html.escape(r.get('timestamp', '')[:19])}</td>"
            f"<td>{html.escape(r.get('device_id', 'unknown'))}</td>"
            f"<td>{html.escape(r.get('sender', ''))}</td>"
            f"<td>{html.escape(r.get('text', '')[:80])}</td>"
            f"<td><b>{html.escape(r.get('label', ''))}</b> ({html.escape(r.get('spam_prob', ''))})</td>"
            "</tr>"
        )

    device_badges = "".join(f"<li>{html.escape(d)}</li>" for d in devices) or "<li>No devices yet</li>"

    return HTMLResponse(f"""
    <!doctype html>
    <html>
    <head>
      <title>SMS Guard Admin Dashboard</title>
      <style>
        body {{ font-family: sans-serif; margin: 24px; background: #f7f8fa; }}
        .cards {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; }}
        .card {{ background: #fff; padding: 14px 18px; border-radius: 10px; box-shadow: 0 1px 4px rgba(0,0,0,.08); min-width: 140px; }}
        table {{ width: 100%; border-collapse: collapse; background: #fff; }}
        th, td {{ padding: 8px 10px; border-bottom: 1px solid #eee; text-align: left; font-size: 13px; }}
        a.btn {{ display: inline-block; padding: 8px 14px; background: #1976d2; color: #fff; text-decoration: none; border-radius: 6px; margin-bottom: 16px; }}
      </style>
    </head>
    <body>
      <h2>SMS Guard — Admin Dashboard</h2>
      <div class="cards">
        <div class="card"><div>Unique Devices</div><h3>{len(devices)}</h3></div>
        <div class="card"><div>Total SMS</div><h3>{total}</h3></div>
        <div class="card"><div>Spam Detected</div><h3>{spam_count}</h3></div>
        <div class="card"><div>Safe SMS</div><h3>{safe_count}</h3></div>
      </div>
      <a class="btn" href="/admin/download?key={html.escape(key)}">Download CSV Dataset</a>
      <h3>Active Devices</h3>
      <ul>{device_badges}</ul>
      <h3>Recent Predictions (Latest 50)</h3>
      <table>
        <tr><th>Time (UTC)</th><th>Device ID</th><th>Sender</th><th>Text</th><th>Result</th></tr>
        {recent_html or '<tr><td colspan="5">No predictions yet</td></tr>'}
      </table>
    </body>
    </html>
    """)


@app.get("/admin/download")
def download_csv(key: str = Query(default="")):
    if not ADMIN_KEY:
        raise HTTPException(status_code=503, detail="ADMIN_KEY environment variable is not configured")
    if not hmac.compare_digest(key, ADMIN_KEY):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    if not LOG_PATH.exists():
        raise HTTPException(status_code=404, detail="No log file yet")
    return FileResponse(path=str(LOG_PATH), filename="received_sms_log.csv", media_type="text/csv")
