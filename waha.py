"""Klien ringan untuk WAHA (tanpa dependensi tambahan; memakai urllib.request)."""
import base64
import json
import os
from pathlib import Path
from urllib import error, request


def config():
    base = os.environ.get("WHATSAPP_API_URL", "").rstrip("/")
    key = os.environ.get("WHATSAPP_API_KEY", "")
    session = os.environ.get("WAHA_SESSION", "bot-kepmo")
    if not base:
        raise ValueError("WHATSAPP_API_URL belum disetel")
    return base, key, session


def _call(method, path, body=None):
    base, key, _ = config()
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if key:
        headers["X-Api-Key"] = key
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = request.Request(f"{base}{path}", data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"WAHA {method} {path} gagal ({exc.code}): {detail}") from exc


def ensure_session(webhook_url=None, webhook_api_key=None):
    """Buat session WAHA baru (default: bot-kepmo) dan hidupkan bila belum ada."""
    _, _, session = config()
    payload = {"name": session, "start": True}
    if webhook_url:
        wh = {"url": webhook_url, "events": ["message", "message.edited"]}
        if webhook_api_key:
            wh["customHeaders"] = [{"name": "X-API-Key", "value": webhook_api_key}]
        payload["config"] = {"webhooks": [wh]}
    try:
        return _call("POST", "/api/sessions", payload)
    except RuntimeError as exc:
        # Jika session sudah ada (422/409), ambil status atau update config.
        if "(409)" in str(exc) or "(422)" in str(exc):
            if webhook_url:
                _call("PUT", f"/api/sessions/{session}", {"config": payload["config"]})
            return _call("POST", f"/api/sessions/{session}/start")
        raise


def list_groups():
    """Ambil daftar grup WhatsApp (id JID dan nama) dari session WAHA aktif."""
    _, _, session = config()
    chats = _call("GET", f"/api/{session}/chats")
    groups = []
    for c in chats if isinstance(chats, list) else []:
        cid = c.get("id", "")
        if isinstance(cid, dict):
            cid = cid.get("_serialized", "")
        if isinstance(cid, str) and cid.endswith("@g.us"):
            groups.append({"id": cid, "name": c.get("name") or c.get("subject") or ""})
    return groups


def session_status():
    """Cek status session WAHA saat ini tanpa melempar error ke caller."""
    try:
        _, _, session = config()
        data = _call("GET", f"/api/sessions/{session}")
        st = data.get("status", "UNKNOWN")
        return {"ok": st in ("WORKING", "SCAN_QR_CODE", "STARTING"), "session": session, "status": st, "error": None}
    except Exception as exc:
        return {"ok": False, "session": os.environ.get("WAHA_SESSION", "bot-kepmo"), "status": "ERROR", "error": str(exc)}


def send_text(chat_id, text):
    """Kirim pesan teks ke chat/grup tertentu melalui WAHA."""
    _, _, session = config()
    return _call("POST", "/api/sendText", {"session": session, "chatId": chat_id, "text": text})


def send_file(chat_id, file_path, caption="",
              mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"):
    """Kirim lampiran file (mis. workbook .xlsx) ke chat/grup melalui WAHA."""
    _, _, session = config()
    p = Path(file_path)
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return _call("POST", "/api/sendFile", {
        "session": session,
        "chatId": chat_id,
        "caption": caption,
        "file": {"mimetype": mimetype, "filename": p.name, "data": b64},
    })
