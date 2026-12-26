import csv
import hmac
import html
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

import joblib
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from sms_rules import classify_sms_hybrid, mask_sensitive
from train_model import train

BASE_DIR = Path(__file__).parent
MODEL_PATH = BASE_DIR / "spam_model.joblib"
META_PATH = BASE_DIR / "model_meta.json"
LOG_PATH = BASE_DIR / "received_sms_log.csv"
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
LOG_LOCK = threading.Lock()
CSV_HEADERS = [
    "timestamp",
    "device_id",
    "sender",
    "text",
    "label",
    "category",
    "tx_type",
    "amount",
    "reason",
    "spam_prob",
]


def _sanitize_csv_cell(value: str) -> str:
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _load_or_train() -> tuple[object, dict[str, object]]:
    if not MODEL_PATH.exists() or not META_PATH.exists():
        meta = train(out_path=str(MODEL_PATH), meta_path=str(META_PATH))
    else:
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    loaded_model = joblib.load(MODEL_PATH)
    return loaded_model, meta


model, model_meta = _load_or_train()
app = FastAPI(title="SMS Guard Spam Detection API", version=str(model_meta.get("version", "2.0.0")))


class SmsRequest(BaseModel):
    device_id: str = Field(default="unknown", max_length=128)
    sender: str = Field(default="Unknown", max_length=128)
    text: str = Field(min_length=1, max_length=2000)


def _check_admin_key(query_key: str, header_key: str | None) -> tuple[bool, bool]:
    """Returns (is_configured, is_authorized)."""
    if not ADMIN_KEY:
        return False, False
    candidate = header_key if header_key is not None else query_key
    if not candidate:
        return True, False
    return True, hmac.compare_digest(candidate, ADMIN_KEY)


def _append_log(req: SmsRequest, safe_text: str, result: dict[str, object]) -> None:
    with LOG_LOCK:
        file_exists = LOG_PATH.exists() and LOG_PATH.stat().st_size > 0
        with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(CSV_HEADERS)
            writer.writerow([
                datetime.now(timezone.utc).isoformat(),
                _sanitize_csv_cell(req.device_id.strip() or "unknown"),
                _sanitize_csv_cell(req.sender.strip() or "Unknown"),
                _sanitize_csv_cell(safe_text),
                result["label"],
                result["category"],
                result["tx_type"],
                result["amount"],
                _sanitize_csv_cell(str(result["reason"])),
                result["spam_probability"],
            ])


def _read_logs() -> list[dict[str, str]]:
    if not LOG_PATH.exists():
        return []
    with LOG_LOCK:
        with LOG_PATH.open("r", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    # Backwards-compatible defaults for older 6-column log rows
    for r in rows:
        if not r.get("category"):
            r["category"] = "spam" if r.get("label") == "spam" else "general"
        r.setdefault("tx_type", "none")
        r.setdefault("amount", "0.0")
        r.setdefault("reason", "")
    return rows


@app.get("/", response_class=HTMLResponse)
def root():
    version = html.escape(str(model_meta.get("version", "2.0.0")))
    model_name = html.escape(str(model_meta.get("selected_model", "logreg")))
    samples = html.escape(str(model_meta.get("num_samples", 0)))
    test_f1 = html.escape(str(model_meta.get("test_macro_f1", "N/A")))
    return HTMLResponse(f"""
    <!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>SMS Guard API — Status</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 24px; background: #f8fafc; color: #0f172a; }}
        .wrap {{ max-width: 680px; margin: 40px auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 28px; box-shadow: 0 4px 16px rgba(15,23,42,.05); }}
        .pill {{ display: inline-block; padding: 4px 10px; border-radius: 999px; background: #ecfdf5; color: #047857; font-size: 12px; font-weight: 700; }}
        h1 {{ margin: 12px 0 6px; font-size: 24px; }}
        p {{ color: #475569; margin: 0 0 18px; line-height: 1.5; }}
        .meta {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin-bottom: 20px; }}
        .box {{ background: #f1f5f9; border-radius: 12px; padding: 12px; }}
        .box small {{ color: #64748b; display: block; font-size: 11px; text-transform: uppercase; }}
        .box strong {{ font-size: 16px; }}
        .links {{ display: flex; flex-wrap: wrap; gap: 10px; }}
        a {{ text-decoration: none; padding: 10px 16px; border-radius: 10px; font-weight: 600; font-size: 14px; background: #2563eb; color: #fff; }}
        a.sec {{ background: #e2e8f0; color: #0f172a; }}
      </style>
    </head>
    <body>
      <main class="wrap">
        <span class="pill">API RUNNING • v{version}</span>
        <h1>SMS Guard Spam &amp; Payment Detection API</h1>
        <p>Hybrid ML + rule engine distinguishing genuine bank/UPI transactions, safe messages, and SMS spam/phishing.</p>
        <div class="meta">
          <div class="box"><small>Model</small><strong>{model_name}</strong></div>
          <div class="box"><small>Training Samples</small><strong>{samples}</strong></div>
          <div class="box"><small>Test Macro-F1</small><strong>{test_f1}</strong></div>
        </div>
        <div class="links">
          <a href="/docs">Interactive API Docs</a>
          <a class="sec" href="/health">Health JSON</a>
          <a class="sec" href="/admin">Admin Dashboard</a>
        </div>
      </main>
    </body>
    </html>
    """)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_loaded": model is not None,
        "version": model_meta.get("version", "2.0.0"),
        "selected_model": model_meta.get("selected_model", "unknown"),
        "classes": list(model.classes_),
        "num_samples": model_meta.get("num_samples", 0),
        "cv_macro_f1": model_meta.get("cv_macro_f1", {}),
        "test_macro_f1": model_meta.get("test_macro_f1", None),
    }


@app.post("/predict")
def predict(req: SmsRequest):
    cleaned_text = req.text.strip()
    if not cleaned_text:
        raise HTTPException(status_code=422, detail="SMS text cannot be blank")

    safe_text = mask_sensitive(cleaned_text)
    probs = model.predict_proba([safe_text])[0]
    classes = list(model.classes_)
    ml_probs = {str(cls): float(p) for cls, p in zip(classes, probs)}

    result = classify_sms_hybrid(cleaned_text, ml_probs)
    _append_log(req, safe_text, result)
    return result


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    key: str = Query(default=""),
    x_admin_key: str | None = Header(default=None),
):
    is_configured, is_authorized = _check_admin_key(key, x_admin_key)
    if not is_configured:
        return HTMLResponse(
            "<h3>ADMIN_KEY environment variable is not configured on this server.</h3>",
            status_code=503,
        )
    if not is_authorized:
        err_html = (
            '<div style="background:#fef2f2;color:#991b1b;padding:10px;border-radius:8px;'
            'margin-bottom:10px;font-size:13px;">Invalid Admin Key. Please try again.</div>'
            if (key or x_admin_key)
            else ""
        )
        return HTMLResponse(
            f"""
            <!doctype html>
            <html lang="en"><head>
            <meta charset="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>SMS Guard Admin Login</title>
            <style>
              * {{ box-sizing: border-box; }}
              body {{ font-family: system-ui, sans-serif; background: #f8fafc; margin: 0; padding: 20px; }}
              .card {{ max-width: 380px; margin: 80px auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 24px; }}
              input, button {{ width: 100%; padding: 12px; border-radius: 10px; font-size: 14px; margin-top: 10px; }}
              input {{ border: 1px solid #cbd5e1; }}
              button {{ border: none; background: #2563eb; color: #fff; font-weight: 700; cursor: pointer; }}
            </style></head>
            <body><div class="card"><h2>SMS Guard Admin</h2>{err_html}
            <form method="get" action="/admin">
              <input type="password" name="key" placeholder="Enter Admin Key" required />
              <button type="submit">Open Dashboard</button>
            </form></div></body></html>
            """,
            status_code=401 if (key or x_admin_key) else 200,
        )

    rows = _read_logs()
    devices = sorted({r.get("device_id", "unknown") for r in rows})
    total = len(rows)
    spam_count = sum(1 for r in rows if r.get("category") == "spam" or r.get("label") == "spam")
    tx_count = sum(1 for r in rows if r.get("category") == "transaction")
    general_count = max(0, total - spam_count - tx_count)

    recent_html = ""
    for r in reversed(rows[-100:]):
        cat = (r.get("category") or "general").lower()
        badge_cls = "spam" if cat == "spam" else ("tx" if cat == "transaction" else "gen")
        reason = r.get("reason") or ""
        tx_type = (r.get("tx_type") or "").upper()
        amount = r.get("amount") or ""
        badge_label = cat.upper()
        if cat == "transaction" and tx_type in ("CREDIT", "DEBIT"):
            badge_label = f"{tx_type} ₹{amount}"
        elif reason:
            badge_label = f"{cat.upper()} • {reason}"
        recent_html += (
            f"<tr data-cat='{html.escape(cat)}'>"
            f"<td>{html.escape(r.get('timestamp', '')[:19])}</td>"
            f"<td>{html.escape(r.get('device_id', 'unknown'))}</td>"
            f"<td>{html.escape(r.get('sender', ''))}</td>"
            f"<td>{html.escape(r.get('text', '')[:90])}</td>"
            f"<td><span class='badge {badge_cls}'>{html.escape(badge_label)}</span></td>"
            "</tr>"
        )

    device_badges = "".join(f"<li>{html.escape(d)}</li>" for d in devices) or "<li>No devices yet</li>"
    download_href = f"/admin/download?key={html.escape(key)}" if key else "/admin/download"

    return HTMLResponse(f"""
    <!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>SMS Guard Admin Dashboard</title>
      <style>
        * {{ box-sizing: border-box; }}
        body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 20px; background: #f8fafc; color: #0f172a; }}
        .container {{ max-width: 1120px; margin: 0 auto; }}
        .header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }}
        .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px; }}
        .card {{ background: #fff; padding: 16px; border-radius: 14px; border: 1px solid #e2e8f0; }}
        .card small {{ color: #64748b; font-size: 11px; font-weight: 700; text-transform: uppercase; }}
        .card h3 {{ margin: 6px 0 0; font-size: 24px; }}
        .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }}
        .toolbar input {{ flex: 1; min-width: 200px; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 10px; font-size: 14px; }}
        .fbtn {{ padding: 8px 14px; border-radius: 999px; border: 1px solid #cbd5e1; background: #fff; cursor: pointer; font-weight: 600; font-size: 13px; }}
        .fbtn.active {{ background: #0f172a; color: #fff; border-color: #0f172a; }}
        a.btn {{ display: inline-block; padding: 10px 16px; background: #2563eb; color: #fff; text-decoration: none; border-radius: 10px; font-weight: 600; font-size: 13px; }}
        .table-wrap {{ width: 100%; overflow-x: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; }}
        table {{ width: 100%; border-collapse: collapse; min-width: 680px; }}
        th, td {{ padding: 10px 12px; border-bottom: 1px solid #f1f5f9; text-align: left; font-size: 13px; }}
        th {{ background: #f8fafc; font-size: 11px; text-transform: uppercase; color: #64748b; }}
        .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
        .badge.spam {{ background: #fff7ed; color: #c2410c; }}
        .badge.tx {{ background: #ecfdf5; color: #047857; }}
        .badge.gen {{ background: #f1f5f9; color: #475569; }}
      </style>
    </head>
    <body>
      <div class="container">
        <div class="header">
          <div>
            <h2 style="margin:0;">SMS Guard — Admin Dashboard</h2>
            <small style="color:#64748b;">Model: {html.escape(str(model_meta.get('selected_model','')))} • Test F1: {html.escape(str(model_meta.get('test_macro_f1','N/A')))} • Samples: {html.escape(str(model_meta.get('num_samples',0)))}</small>
          </div>
          <a class="btn" href="{download_href}">Download CSV Dataset</a>
        </div>
        <div class="cards">
          <div class="card"><small>Unique Devices</small><h3>{len(devices)}</h3></div>
          <div class="card"><small>Total SMS</small><h3>{total}</h3></div>
          <div class="card"><small>Payments / Tx</small><h3 style="color:#047857;">{tx_count}</h3></div>
          <div class="card"><small>Spam Detected</small><h3 style="color:#c2410c;">{spam_count}</h3></div>
          <div class="card"><small>General Safe</small><h3>{general_count}</h3></div>
        </div>
        <h3>Recent Predictions (Latest 100)</h3>
        <div class="toolbar">
          <input id="search" type="search" placeholder="Search sender, message, or device..." />
          <button class="fbtn active" data-filter="all">All</button>
          <button class="fbtn" data-filter="transaction">Payments</button>
          <button class="fbtn" data-filter="spam">Spam</button>
          <button class="fbtn" data-filter="general">General</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Time (UTC)</th><th>Device ID</th><th>Sender</th><th>Text (Masked)</th><th>Classification</th></tr></thead>
            <tbody id="rows">
              {recent_html or '<tr><td colspan="5">No predictions yet</td></tr>'}
            </tbody>
          </table>
        </div>
        <h3>Active Devices</h3>
        <ul>{device_badges}</ul>
      </div>
      <script>
        let activeFilter = 'all', q = '', timer = null;
        function apply() {{
          document.querySelectorAll('#rows tr[data-cat]').forEach(tr => {{
            const cat = tr.getAttribute('data-cat');
            const txt = tr.textContent.toLowerCase();
            const show = (activeFilter === 'all' || cat === activeFilter) && (!q || txt.includes(q));
            tr.style.display = show ? '' : 'none';
          }});
        }}
        document.getElementById('search').addEventListener('input', e => {{
          clearTimeout(timer);
          timer = setTimeout(() => {{ q = e.target.value.trim().toLowerCase(); apply(); }}, 300);
        }});
        document.querySelectorAll('.fbtn').forEach(btn => {{
          btn.addEventListener('click', () => {{
            document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            activeFilter = btn.getAttribute('data-filter');
            apply();
          }});
        }});
      </script>
    </body>
    </html>
    """)


@app.get("/admin/download")
def download_csv(
    key: str = Query(default=""),
    x_admin_key: str | None = Header(default=None),
):
    is_configured, is_authorized = _check_admin_key(key, x_admin_key)
    if not is_configured:
        raise HTTPException(status_code=503, detail="ADMIN_KEY environment variable is not configured")
    if not is_authorized:
        raise HTTPException(status_code=401, detail="Invalid admin key")
    if not LOG_PATH.exists():
        raise HTTPException(status_code=404, detail="No log file yet")
    return FileResponse(path=str(LOG_PATH), filename="received_sms_log.csv", media_type="text/csv")
