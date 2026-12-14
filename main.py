import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from secrets import compare_digest

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from dispatcher import dispatch_hsd, dispatch_recap
from gas_parser import parse_report
from recap import Nomination, build_recap, next_stock_available
from store import active_reports, dashboard_snapshot, process_message
import waha

log = logging.getLogger("gasbot")
_stop_scheduler = threading.Event()


def _scheduler_loop():
    """Cek tiap 60 detik: mulai pukul 04.00 kirim rekap H-1 bila lengkap; tunda hingga lengkap."""
    while not _stop_scheduler.wait(60):
        now = datetime.now()
        if now.hour < 4:
            continue
        target = now.date() - timedelta(days=1)
        try:
            with connect() as db:
                res = dispatch_recap(db, target)
            if res.get("status") == "dispatched":
                log.info("Scheduler dispatch %s: %s", target, res.get("results"))
        except Exception:
            log.exception("Scheduler gagal memproses %s", target)


@asynccontextmanager
async def lifespan(_app):
    enabled = os.environ.get("GASBOT_SCHEDULER_ENABLED", "").lower() in ("1", "true", "yes")
    if enabled:
        _stop_scheduler.clear()
        threading.Thread(target=_scheduler_loop, name="gasbot-scheduler", daemon=True).start()
        log.info("Penjadwal 04.00 WIB aktif.")
    yield
    _stop_scheduler.set()


app = FastAPI(title="GASBOT Inbox", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


def authorize(x_api_key: str = Header(default="")):
    expected = os.environ.get("GASBOT_KEY", "")
    if not expected or not compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "Kunci akses tidak valid")


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5)


def allowed_chats():
    """ID chat/grup WAHA yang diizinkan, dipisah koma. Kosong = semua (hanya untuk uji lokal)."""
    return {c.strip() for c in os.environ.get("GASBOT_ALLOWED_CHATS", "").split(",") if c.strip()}


@app.post("/reports/preview", dependencies=[Depends(authorize)])
def preview(payload: dict):
    if not isinstance(payload.get("body"), str):
        raise HTTPException(422, "body harus teks laporan satu supplier")
    try:
        return parse_report(payload["body"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/webhooks/waha", dependencies=[Depends(authorize)])
def receive(event: dict):
    ev_type = event.get("event")
    if ev_type not in ("message", "message.edited"):
        return {"result": "ignored"}
    payload = event.get("payload")
    if not isinstance(payload, dict):
        raise HTTPException(422, "payload harus objek")
    if payload.get("fromMe") is True:
        return {"result": "ignored"}
    session, mid, sender = event.get("session"), payload.get("id"), payload.get("from")
    if not all(isinstance(v, str) and v.strip() for v in (session, mid, sender)):
        raise HTTPException(422, "session, payload.id dan payload.from wajib berupa teks")
    allowed = allowed_chats()
    if allowed and sender not in allowed:
        return {"result": "ignored"}
    # Pesan yang diedit memakai message_id sama; tambah penanda edit agar versi baru tetap tersimpan.
    if ev_type == "message.edited":
        ts = payload.get("editedAt") or payload.get("timestamp") or "edit"
        mid = f"{mid}#edit-{ts}"
    with connect() as db:
        saved = db.execute("""INSERT INTO gasbot_messages (session, message_id, sender, raw_event)
            VALUES (%s,%s,%s,%s) ON CONFLICT (session,message_id) DO NOTHING RETURNING id""",
            (session, mid, sender, Jsonb(event))).fetchone()
        if not saved:
            return {"result": "duplicate"}
        db.commit()  # pesan mentah tetap tersimpan walau pemrosesan gagal
        outcome = process_message(db, saved["id"], payload.get("body"))
        db.commit()
        # Otomatis kirim laporan HSD begitu pesan valid dari KEPMO-NIAGA masuk.
        auto_hsd = os.environ.get("GASBOT_HSD_AUTO_DISPATCH", "true").lower() in ("1", "true", "yes")
        if (auto_hsd and outcome.get("status") == "diproses" and outcome.get("supplier") == "HSD"
                and os.environ.get("GASBOT_OUTPUT_HSD_CHATS", "").strip()):
            try:
                outcome["hsd_dispatch"] = dispatch_hsd(db, date.fromisoformat(outcome["report_date"]))
            except Exception:
                log.exception("Gagal kirim otomatis HSD %s", outcome.get("report_date"))
    # Notifikasi hanya ke operator bila format pesan bermasalah; dilarang reply ke grup supplier.
    if outcome.get("status") == "perlu_cek":
        op_chat = os.environ.get("GASBOT_OPERATOR_CHAT", "").strip()
        if op_chat:
            try:
                waha.send_text(op_chat, f"[GASBOT perlu_cek #{saved['id']}] Pengirim: {sender}\nAlasan: {outcome.get('error')}")
            except Exception:
                log.exception("Gagal mengirim notifikasi error ke operator")
    return {"result": "stored", **outcome}


@app.get("/messages", dependencies=[Depends(authorize)])
def messages(limit: int = Query(50, ge=1, le=100)):
    with connect() as db:
        return db.execute("SELECT * FROM gasbot_messages ORDER BY id DESC LIMIT %s", (limit,)).fetchall()


@app.get("/reports", dependencies=[Depends(authorize)])
def reports(report_date: date):
    """Semua versi laporan pada satu tanggal, versi aktif lebih dulu."""
    with connect() as db:
        return db.execute("""SELECT r.*, m.received_at FROM gasbot_reports r
            JOIN gasbot_messages m ON m.id = r.source_message_id
            WHERE r.report_date=%s ORDER BY r.supplier, r.is_active DESC, r.version DESC""",
            (report_date,)).fetchall()


class NominationIn(BaseModel):
    gsa: Decimal = Field(default=Decimal(0), ge=0)
    swap: Decimal = Field(ge=0)
    stock: Decimal = Field(default=Decimal(0), ge=0)


class RecapRequest(BaseModel):
    report_date: date | None = None
    pgn_body: str | None = None
    phe_body: str | None = None
    p3bs_body: str | None = None
    nomination: NominationIn | None = None
    stock_available: Decimal | None = None
    prev_stock_available: Decimal | None = None
    nom_cum_swap: Decimal = Field(ge=0)


@app.post("/recap/preview", dependencies=[Depends(authorize)])
def recap_preview(req: RecapRequest):
    """Pratinjau teks rekap; tidak mengirim apa pun.

    Isi pgn_body + phe_body untuk mencoba dari teks pesan, atau report_date untuk memakai
    versi aktif di database. Nominasi bisa dari p3bs_body, field nomination, atau P3BS aktif di DB.
    Stok tersedia bisa diisi langsung (override) atau dihitung otomatis dari prev_stock_available.
    """
    try:
        found = {}
        if req.pgn_body is not None and req.phe_body is not None:
            pgn, phe = parse_report(req.pgn_body), parse_report(req.phe_body)
            sources = {"PGN": "teks", "PHE": "teks"}
        elif req.report_date is not None:
            with connect() as db:
                found = active_reports(db, req.report_date)
            missing = [s for s in ("PGN", "PHE") if s not in found]
            if missing:
                raise HTTPException(409, f"Laporan belum masuk: {', '.join(missing)}")
            pgn, phe = found["PGN"], found["PHE"]
            sources = {s: {"report_id": found[s]["id"], "version": found[s]["version"]} for s in ("PGN", "PHE")}
        else:
            raise HTTPException(422, "Isi pgn_body dan phe_body, atau report_date")

        if req.p3bs_body is not None:
            p3bs = parse_report(req.p3bs_body)
            nom = Nomination.from_p3bs(p3bs)
            sources["P3BS"] = "teks"
        elif req.nomination is not None:
            n = req.nomination
            nom = Nomination(n.gsa, n.swap, n.stock)
        elif "P3BS" in found:
            nom = Nomination.from_p3bs(found["P3BS"])
            sources["P3BS"] = {"report_id": found["P3BS"]["id"], "version": found["P3BS"]["version"]}
        else:
            raise HTTPException(422, "Isi nomination atau p3bs_body (atau pastikan nominasi P3BS sudah masuk)")

        if req.stock_available is not None:
            stock_avail = req.stock_available
        elif req.prev_stock_available is not None:
            mv = next_stock_available(req.prev_stock_available, Decimal(pgn["metrics"]["energy_bbtud"]), nom)
            stock_avail = mv.closing
        else:
            raise HTTPException(422, "Isi stock_available atau prev_stock_available")

        text, warnings = build_recap(pgn, phe, nom, stock_avail, req.nom_cum_swap)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"text": text, "warnings": warnings, "sources": sources}


class DispatchRequest(BaseModel):
    report_date: date | None = None
    dry_run: bool = False
    force: bool = False
    nom_cum_swap_override: Decimal | None = Field(default=None, ge=0)


@app.post("/recap/dispatch", dependencies=[Depends(authorize)])
def recap_dispatch(req: DispatchRequest):
    """Susun rekap & workbook dashboard lalu kirim ke grup Output Gas (atau dry_run)."""
    target = req.report_date or (datetime.now().date() - timedelta(days=1))
    try:
        with connect() as db:
            return dispatch_recap(db, target, dry_run=req.dry_run, force=req.force,
                                  nom_cum_swap_override=req.nom_cum_swap_override)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class HsdDispatchRequest(BaseModel):
    report_date: date | None = None
    dry_run: bool = False
    force: bool = False
    receipt_today_l: Decimal = Field(default=Decimal(0), ge=0)


@app.post("/hsd/dispatch", dependencies=[Depends(authorize)])
def hsd_dispatch(req: HsdDispatchRequest):
    """Susun laporan WhatsApp HSD untuk satu tanggal lalu kirim ke GASBOT_OUTPUT_HSD_CHATS (atau dry_run)."""
    target = req.report_date or (datetime.now().date() - timedelta(days=1))
    try:
        with connect() as db:
            return dispatch_hsd(db, target, dry_run=req.dry_run, force=req.force,
                                receipt_today_l=req.receipt_today_l)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/preview", response_class=HTMLResponse)
def preview_page():
    """Halaman pratinjau rekap untuk operator; semua permintaan data tetap memakai X-API-Key."""
    return (Path(__file__).parent / "preview.html").read_text(encoding="utf-8")


@app.get("/waha/groups", dependencies=[Depends(authorize)])
def waha_groups():
    """Daftar grup WhatsApp beserta JID (... @g.us) dari session WAHA aktif."""
    try:
        return waha.list_groups()
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/dashboard/status", dependencies=[Depends(authorize)])
def dashboard_status(report_date: date | None = None):
    """Status koneksi, alur harian (flow), dan daftar error untuk halaman monitoring."""
    target_date = report_date or (datetime.now().date() - timedelta(days=1))
    waha_info = waha.session_status()
    try:
        with connect() as db:
            snap = dashboard_snapshot(db, target_date)
        pg_info = {"ok": True, "error": None}
    except Exception as exc:
        pg_info = {"ok": False, "error": str(exc)}
        snap = {
            "report_date": target_date.isoformat(),
            "message_counts": {},
            "active_reports": {},
            "stock": None,
            "day_dispatches": [],
            "recent_dispatches": [],
            "errors": [],
            "recent_messages": [],
        }

    # Pemeriksaan silang antara PGN Max dan total nominasi P3BS agar anomali langsung terlihat.
    flow_warnings = []
    act = snap.get("active_reports") or {}
    if "PGN" in act and "P3BS" in act:
        try:
            pgn_max = Decimal(act["PGN"]["metrics"]["nomination_max_bbtud"])
            p3_nom = Nomination.from_p3bs(act["P3BS"])
            if pgn_max != p3_nom.total:
                flow_warnings.append(f"Max nominasi PGN ({pgn_max}) berbeda dengan total P3BS CL ({p3_nom.total})")
        except Exception as exc:
            flow_warnings.append(f"Gagal membandingkan PGN vs P3BS: {exc}")

    return {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "connections": {"postgres": pg_info, "waha": waha_info},
        "flow_warnings": flow_warnings,
        **snap,
    }


@app.get("/", response_class=HTMLResponse)
@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page():
    """Halaman monitoring flow dan error GASBOT; data tetap diambil memakai X-API-Key."""
    return (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8")
