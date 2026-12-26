import csv
import hmac
import html
import io
import json
import os
import threading
from pathlib import Path

import joblib
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

import db
from sms_rules import classify_sms_hybrid, mask_sensitive
from train_model import train

BASE_DIR = Path(__file__).parent
MODEL_PATH = BASE_DIR / "spam_model.joblib"
META_PATH = BASE_DIR / "model_meta.json"
DB_PATH = Path(os.environ.get("DB_PATH", str(BASE_DIR / "sms_guard.db")))
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
MODEL_LOCK = threading.Lock()
ALLOWED_FEEDBACK = {"spam", "transaction", "general"}
CSV_HEADERS = [
    "id",
    "created_at",
    "device_id",
    "sender",
    "text",
    "label",
    "category",
    "tx_type",
    "amount",
    "reason",
    "spam_prob",
    "confidence",
    "feedback_label",
]


def _sanitize_csv_cell(value: object) -> str:
    s = str(value if value is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _load_or_train() -> tuple[object, dict[str, object]]:
    if not MODEL_PATH.exists() or not META_PATH.exists():
        meta = train(out_path=str(MODEL_PATH), meta_path=str(META_PATH))
    else:
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    loaded_model = joblib.load(MODEL_PATH)
    return loaded_model, meta


db.init_db(DB_PATH)
model, model_meta = _load_or_train()
app = FastAPI(title="SMS Guard Spam Detection API", version=str(model_meta.get("version", "2.1.0")))


class SmsRequest(BaseModel):
    device_id: str = Field(default="unknown", max_length=128)
    sender: str = Field(default="Unknown", max_length=128)
    text: str = Field(min_length=1, max_length=2000)


class FeedbackRequest(BaseModel):
    device_id: str = Field(default="unknown", max_length=128)
    sender: str = Field(default="Unknown", max_length=128)
    text: str = Field(min_length=1, max_length=2000)
    correct_category: str = Field(min_length=4, max_length=20)


class AdminFeedbackRequest(BaseModel):
    event_id: int = Field(ge=1)
    correct_category: str = Field(min_length=4, max_length=20)


def _check_admin_key(query_key: str, header_key: str | None) -> tuple[bool, bool]:
    """Returns (is_configured, is_authorized)."""
    if not ADMIN_KEY:
        return False, False
    candidate = header_key if header_key is not None else query_key
    if not candidate:
        return True, False
    return True, hmac.compare_digest(candidate, ADMIN_KEY)


@app.get("/", response_class=HTMLResponse)
def root():
    with MODEL_LOCK:
        version = html.escape(str(model_meta.get("version", "2.1.0")))
        model_name = html.escape(str(model_meta.get("selected_model", "logreg")))
        samples = html.escape(str(model_meta.get("num_samples", 0)))
        test_f1 = html.escape(str(model_meta.get("test_macro_f1", "N/A")))
    stats = db.get_summary_stats(DB_PATH)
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
        .wrap {{ max-width: 720px; margin: 36px auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 28px; box-shadow: 0 4px 16px rgba(15,23,42,.05); }}
        .pill {{ display: inline-block; padding: 4px 10px; border-radius: 999px; background: #ecfdf5; color: #047857; font-size: 12px; font-weight: 700; }}
        h1 {{ margin: 12px 0 6px; font-size: 24px; }}
        p {{ color: #475569; margin: 0 0 18px; line-height: 1.5; }}
        .meta {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-bottom: 20px; }}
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
        <p>Separates genuine bank/UPI payments, safe messages, and spam across connected phones. Masked messages are stored in SQLite for verified feedback retraining.</p>
        <div class="meta">
          <div class="box"><small>Model</small><strong>{model_name}</strong></div>
          <div class="box"><small>Training Samples</small><strong>{samples}</strong></div>
          <div class="box"><small>Test Macro-F1</small><strong>{test_f1}</strong></div>
          <div class="box"><small>Connected Devices</small><strong>{stats['unique_devices']}</strong></div>
          <div class="box"><small>Saved SMS</small><strong>{stats['total_sms']}</strong></div>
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
    stats = db.get_summary_stats(DB_PATH)
    with MODEL_LOCK:
        return {
            "status": "ok",
            "model_loaded": model is not None,
            "storage": "sqlite",
            "version": model_meta.get("version", "2.1.0"),
            "selected_model": model_meta.get("selected_model", "unknown"),
            "classes": list(model.classes_),
            "num_samples": model_meta.get("num_samples", 0),
            "cv_macro_f1": model_meta.get("cv_macro_f1", {}),
            "test_macro_f1": model_meta.get("test_macro_f1", None),
            "total_sms": stats["total_sms"],
            "unique_devices": stats["unique_devices"],
            "feedback_count": stats["feedback_count"],
        }


@app.post("/predict")
def predict(req: SmsRequest):
    cleaned_text = req.text.strip()
    if not cleaned_text:
        raise HTTPException(status_code=422, detail="SMS text cannot be blank")

    safe_text = mask_sensitive(cleaned_text)
    with MODEL_LOCK:
        probs = model.predict_proba([safe_text])[0]
        classes = list(model.classes_)
    ml_probs = {str(cls): float(p) for cls, p in zip(classes, probs)}

    result = classify_sms_hybrid(cleaned_text, ml_probs)
    event_id = db.insert_event(
        device_id=req.device_id.strip() or "unknown",
        sender=req.sender.strip() or "Unknown",
        text=safe_text,
        label=str(result["label"]),
        category=str(result["category"]),
        tx_type=str(result["tx_type"]),
        amount=float(result["amount"]),
        reason=str(result["reason"]),
        spam_prob=float(result["spam_probability"]),
        confidence=float(result["confidence"]),
        db_path=DB_PATH,
    )
    result["event_id"] = event_id
    return result


@app.post("/feedback")
def submit_feedback(req: FeedbackRequest):
    cat = req.correct_category.strip().lower()
    if cat not in ALLOWED_FEEDBACK:
        raise HTTPException(status_code=422, detail="correct_category must be spam, transaction, or general")
    cleaned_text = req.text.strip()
    if not cleaned_text:
        raise HTTPException(status_code=422, detail="SMS text cannot be blank")

    safe_text = mask_sensitive(cleaned_text)
    event_id = db.upsert_feedback(
        device_id=req.device_id.strip() or "unknown",
        sender=req.sender.strip() or "Unknown",
        masked_text=safe_text,
        feedback_label=cat,
        db_path=DB_PATH,
    )
    return {"status": "saved", "event_id": event_id, "feedback_label": cat}


@app.post("/admin/feedback")
def admin_label_event(
    req: AdminFeedbackRequest,
    key: str = Query(default=""),
    x_admin_key: str | None = Header(default=None),
):
    is_configured, is_authorized = _check_admin_key(key, x_admin_key)
    if not is_configured:
        raise HTTPException(status_code=503, detail="ADMIN_KEY environment variable is not configured")
    if not is_authorized:
        raise HTTPException(status_code=401, detail="Invalid admin key")
    cat = req.correct_category.strip().lower()
    if cat not in ALLOWED_FEEDBACK:
        raise HTTPException(status_code=422, detail="Invalid category")
    updated = db.set_feedback_by_id(req.event_id, cat, db_path=DB_PATH)
    if not updated:
        raise HTTPException(status_code=404, detail="Event not found")
    return {"status": "updated", "event_id": req.event_id, "feedback_label": cat}


@app.post("/admin/retrain")
def admin_retrain(
    key: str = Query(default=""),
    x_admin_key: str | None = Header(default=None),
):
    global model, model_meta
    is_configured, is_authorized = _check_admin_key(key, x_admin_key)
    if not is_configured:
        raise HTTPException(status_code=503, detail="ADMIN_KEY environment variable is not configured")
    if not is_authorized:
        raise HTTPException(status_code=401, detail="Invalid admin key")

    extra_rows = db.get_labeled_training_rows(DB_PATH)
    new_meta = train(
        out_path=str(MODEL_PATH),
        meta_path=str(META_PATH),
        extra_samples=extra_rows,
    )
    new_model = joblib.load(MODEL_PATH)
    with MODEL_LOCK:
        model = new_model
        model_meta = new_meta
    return {
        "status": "retrained",
        "feedback_rows_used": len(extra_rows),
        "num_samples": new_meta.get("num_samples", 0),
        "selected_model": new_meta.get("selected_model", ""),
        "test_accuracy": new_meta.get("test_accuracy", 0),
        "test_macro_f1": new_meta.get("test_macro_f1", 0),
    }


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

    stats = db.get_summary_stats(DB_PATH)
    rows = db.list_recent_events(limit=100, db_path=DB_PATH)
    devices = list(stats["devices"])
    with MODEL_LOCK:
        sel_model = html.escape(str(model_meta.get("selected_model", "")))
        test_f1 = html.escape(str(model_meta.get("test_macro_f1", "N/A")))
        num_samples = html.escape(str(model_meta.get("num_samples", 0)))

    recent_html = ""
    for r in rows:
        ev_id = int(r["id"])
        cat = str(r.get("category") or "general").lower()
        fb = str(r.get("feedback_label") or "")
        badge_cls = "spam" if cat == "spam" else ("tx" if cat == "transaction" else "gen")
        reason = str(r.get("reason") or "")
        tx_type = str(r.get("tx_type") or "").upper()
        amount = r.get("amount") or 0
        badge_label = cat.upper()
        if cat == "transaction" and tx_type in ("CREDIT", "DEBIT"):
            badge_label = f"{tx_type} ₹{amount}"
        elif reason:
            badge_label = f"{cat.upper()} • {reason}"
        fb_tag = f"<div style='font-size:10px;color:#047857;margin-top:3px;'>Verified: {html.escape(fb.upper())}</div>" if fb else ""
        recent_html += (
            f"<tr data-cat='{html.escape(cat)}'>"
            f"<td>{html.escape(str(r.get('created_at', ''))[:19])}</td>"
            f"<td>{html.escape(str(r.get('device_id', 'unknown'))[:12])}</td>"
            f"<td>{html.escape(str(r.get('sender', '')))}</td>"
            f"<td>{html.escape(str(r.get('text', ''))[:95])}</td>"
            f"<td><span class='badge {badge_cls}'>{html.escape(badge_label)}</span>{fb_tag}</td>"
            f"<td class='acts'>"
            f"<button class='lbl-btn' onclick=\"labelRow({ev_id}, 'transaction', this)\">Pay</button>"
            f"<button class='lbl-btn' onclick=\"labelRow({ev_id}, 'spam', this)\">Spam</button>"
            f"<button class='lbl-btn' onclick=\"labelRow({ev_id}, 'general', this)\">Safe</button>"
            f"</td>"
            "</tr>"
        )

    device_badges = "".join(f"<li>{html.escape(str(d))}</li>" for d in devices) or "<li>No devices yet</li>"
    key_js = json.dumps(key)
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
        .container {{ max-width: 1180px; margin: 0 auto; }}
        .header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; }}
        .hdr-actions {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
        .note {{ background: #eff6ff; border: 1px solid #bfdbfe; color: #1e3a8a; border-radius: 12px; padding: 10px 14px; font-size: 12.5px; margin-bottom: 16px; }}
        .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px; }}
        .card {{ background: #fff; padding: 14px; border-radius: 14px; border: 1px solid #e2e8f0; }}
        .card small {{ color: #64748b; font-size: 10.5px; font-weight: 700; text-transform: uppercase; }}
        .card h3 {{ margin: 6px 0 0; font-size: 22px; }}
        .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }}
        .toolbar input {{ flex: 1; min-width: 200px; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 10px; font-size: 14px; }}
        .fbtn {{ padding: 8px 14px; border-radius: 999px; border: 1px solid #cbd5e1; background: #fff; cursor: pointer; font-weight: 600; font-size: 13px; }}
        .fbtn.active {{ background: #0f172a; color: #fff; border-color: #0f172a; }}
        a.btn, button.btn {{ display: inline-block; padding: 10px 15px; background: #2563eb; color: #fff; text-decoration: none; border-radius: 10px; font-weight: 600; font-size: 13px; border: none; cursor: pointer; }}
        button.btn.alt {{ background: #0f172a; }}
        .table-wrap {{ width: 100%; overflow-x: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; }}
        table {{ width: 100%; border-collapse: collapse; min-width: 780px; }}
        th, td {{ padding: 10px 12px; border-bottom: 1px solid #f1f5f9; text-align: left; font-size: 13px; vertical-align: top; }}
        th {{ background: #f8fafc; font-size: 11px; text-transform: uppercase; color: #64748b; }}
        .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
        .badge.spam {{ background: #fff7ed; color: #c2410c; }}
        .badge.tx {{ background: #ecfdf5; color: #047857; }}
        .badge.gen {{ background: #f1f5f9; color: #475569; }}
        .acts {{ white-space: nowrap; }}
        .lbl-btn {{ padding: 4px 8px; margin-right: 4px; border: 1px solid #cbd5e1; background: #fff; border-radius: 6px; font-size: 11px; font-weight: 600; cursor: pointer; }}
        .lbl-btn:hover {{ background: #e2e8f0; }}
        #retrainStatus {{ font-size: 12.5px; color: #047857; font-weight: 600; margin-bottom: 10px; }}
      </style>
    </head>
    <body>
      <div class="container">
        <div class="header">
          <div>
            <h2 style="margin:0;">SMS Guard — Admin Dashboard</h2>
            <small style="color:#64748b;">Model: {sel_model} • Test F1: {test_f1} • Training Samples: {num_samples}</small>
          </div>
          <div class="hdr-actions">
            <button class="btn alt" onclick="retrainModel(this)">Retrain Model Now</button>
            <a class="btn" href="{download_href}">Download CSV</a>
          </div>
        </div>
        <div id="retrainStatus"></div>
        <div class="note">
          <strong>Multi-device learning:</strong> Incoming masked SMS from every connected phone are saved in SQLite (<code>sms_events</code>). Verify labels below (or via feedback buttons in the app), then click <strong>Retrain Model Now</strong> to improve the live model safely without self-training bias. <em>Note: On Render Free tier, attach a Persistent Disk and set <code>DB_PATH</code> for permanent storage across restarts.</em>
        </div>
        <div class="cards">
          <div class="card"><small>Devices</small><h3>{stats['unique_devices']}</h3></div>
          <div class="card"><small>Total SMS</small><h3>{stats['total_sms']}</h3></div>
          <div class="card"><small>Payments / Tx</small><h3 style="color:#047857;">{stats['tx_count']}</h3></div>
          <div class="card"><small>Spam</small><h3 style="color:#c2410c;">{stats['spam_count']}</h3></div>
          <div class="card"><small>Safe / General</small><h3>{stats['general_count']}</h3></div>
          <div class="card"><small>Verified Labels</small><h3 style="color:#2563eb;">{stats['feedback_count']}</h3></div>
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
            <thead><tr><th>Time (UTC)</th><th>Device</th><th>Sender</th><th>Text (Masked)</th><th>Prediction</th><th>Verify Label</th></tr></thead>
            <tbody id="rows">
              {recent_html or '<tr><td colspan="6">No predictions yet</td></tr>'}
            </tbody>
          </table>
        </div>
        <h3>Active Devices</h3>
        <ul>{device_badges}</ul>
      </div>
      <script>
        const adminKey = {key_js};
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
        async function labelRow(eventId, cat, btn) {{
          btn.disabled = true;
          const headers = {{ 'Content-Type': 'application/json' }};
          if (adminKey) headers['X-Admin-Key'] = adminKey;
          const res = await fetch('/admin/feedback', {{
            method: 'POST', headers, body: JSON.stringify({{ event_id: eventId, correct_category: cat }})
          }});
          if (res.ok) {{
            btn.textContent = '✓ ' + cat;
            btn.style.background = '#ecfdf5';
          }} else {{
            btn.textContent = 'Err';
            btn.disabled = false;
          }}
        }}
        async function retrainModel(btn) {{
          const st = document.getElementById('retrainStatus');
          btn.disabled = true;
          st.textContent = 'Retraining model on base dataset + verified feedback rows…';
          try {{
            const headers = {{}};
            if (adminKey) headers['X-Admin-Key'] = adminKey;
            const res = await fetch('/admin/retrain', {{ method: 'POST', headers }});
            const data = await res.json();
            if (res.ok) {{
              st.textContent = `Done! Trained on ${{data.num_samples}} samples (${{data.feedback_rows_used}} from device feedback). Model: ${{data.selected_model}}, Test F1: ${{data.test_macro_f1}}. Refreshing…`;
              setTimeout(() => location.reload(), 1200);
            }} else {{
              st.style.color = '#991b1b';
              st.textContent = 'Retrain failed: ' + (data.detail || res.status);
            }}
          }} catch (err) {{
            st.style.color = '#991b1b';
            st.textContent = 'Network error while retraining.';
          }} finally {{
            btn.disabled = false;
          }}
        }}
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

    rows = db.get_all_for_csv(DB_PATH)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADERS)
    for r in rows:
        writer.writerow([_sanitize_csv_cell(r.get(col, "")) for col in CSV_HEADERS])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sms_guard_events.csv"'},
    )
