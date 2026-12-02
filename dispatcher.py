"""Orkestrasi penyusunan rekap, pembaruan stok/workbook, dan pengiriman ke grup WAHA."""
import os
from datetime import date
from decimal import Decimal
from pathlib import Path

from psycopg.types.json import Jsonb

from recap import Nomination, StockMovement, allocate, build_recap, next_stock_available
from store import active_reports
import waha
from workbook_writer import write_dashboard_workbook

OUTPUT_DIR = Path(os.environ.get("GASBOT_OUTPUT_DIR", "/tmp/gasbot_out"))


def _split_chats(env_name):
    return [c.strip() for c in os.environ.get(env_name, "").split(",") if c.strip()]


def output_targets():
    """Kembalikan daftar (chat_id, include_xlsx) tanpa duplikasi tujuan."""
    text_only = _split_chats("GASBOT_OUTPUT_GAS_CHATS")
    with_xlsx = _split_chats("GASBOT_OUTPUT_GAS_XLSX_CHATS")
    xlsx_set = set(with_xlsx)
    ordered, seen = [], set()
    for cid in text_only + with_xlsx:
        if cid not in seen:
            seen.add(cid)
            ordered.append((cid, cid in xlsx_set))
    return ordered


def resolve_stock(db, report_date, real_pgn, nom):
    """Hitung atau ambil saldo stok harian PLN EPI dari gasbot_stock_ledger."""
    existing = db.execute(
        "SELECT opening_bbtu, delta_bbtu, closing_bbtu, is_override FROM gasbot_stock_ledger WHERE report_date=%s",
        (report_date,),
    ).fetchone()
    if existing and existing["is_override"]:
        closing = Decimal(str(existing["closing_bbtu"]))
        opening = Decimal(str(existing["opening_bbtu"])) if existing["opening_bbtu"] is not None else closing
        delta = Decimal(str(existing["delta_bbtu"])) if existing["delta_bbtu"] is not None else (closing - opening)
        return StockMovement(opening=opening, used=max(Decimal(0), -delta), added=max(Decimal(0), delta),
                             delta=delta, closing=closing)

    prev = db.execute(
        "SELECT closing_bbtu FROM gasbot_stock_ledger WHERE report_date < %s ORDER BY report_date DESC LIMIT 1",
        (report_date,),
    ).fetchone()
    if not prev:
        raise ValueError(f"Saldo awal stok sebelum {report_date} belum ada di gasbot_stock_ledger")
    prev_closing = Decimal(str(prev["closing_bbtu"]))
    mv = next_stock_available(prev_closing, real_pgn, nom)
    db.execute(
        """INSERT INTO gasbot_stock_ledger (report_date, opening_bbtu, delta_bbtu, closing_bbtu, is_override, note)
           VALUES (%s, %s, %s, %s, false, 'Hitung otomatis pola Priok')
           ON CONFLICT (report_date) DO UPDATE
           SET opening_bbtu=EXCLUDED.opening_bbtu, delta_bbtu=EXCLUDED.delta_bbtu,
               closing_bbtu=EXCLUDED.closing_bbtu, updated_at=now()
           WHERE NOT gasbot_stock_ledger.is_override""",
        (report_date, mv.opening, mv.delta, mv.closing),
    )
    return mv


def resolve_nom_cum_swap(db, report_date):
    """Jumlahkan nominasi Swap CL sejak tanggal 1 bulan berjalan + base opsional."""
    month_start = report_date.replace(day=1)
    row = db.execute(
        """SELECT coalesce(sum((metrics->>'swap_bbtud')::numeric), 0) AS total
           FROM gasbot_reports
           WHERE supplier='P3BS' AND is_active AND report_date >= %s AND report_date <= %s""",
        (month_start, report_date),
    ).fetchone()
    base = Decimal(os.environ.get("GASBOT_NOM_CUM_SWAP_BASE", "0") or "0")
    return base + Decimal(str(row["total"]))


def dispatch_recap(db, report_date: date, dry_run: bool = False, force: bool = False,
                   nom_cum_swap_override: Decimal | None = None):
    """Susun rekap & workbook untuk report_date lalu kirim ke grup Output Gas bila lengkap."""
    found = active_reports(db, report_date)
    missing = [s for s in ("PGN", "PHE", "P3BS") if s not in found]
    if missing:
        return {"status": "incomplete", "report_date": report_date.isoformat(), "missing": missing}

    pgn, phe, p3bs = found["PGN"], found["PHE"], found["P3BS"]
    nom = Nomination.from_p3bs(p3bs)
    real_pgn = Decimal(pgn["metrics"]["energy_bbtud"])
    alloc = allocate(real_pgn, nom)
    stock_mv = resolve_stock(db, report_date, real_pgn, nom)
    nom_cum = nom_cum_swap_override if nom_cum_swap_override is not None else resolve_nom_cum_swap(db, report_date)

    text, warnings = build_recap(pgn, phe, nom, stock_mv.closing, nom_cum)
    recap_version = int(pgn["version"]) + int(phe["version"]) + int(p3bs["version"]) - 2
    targets = output_targets()

    xlsx_path = None
    if any(inc_xlsx for _, inc_xlsx in targets):
        xlsx_path = write_dashboard_workbook(
            OUTPUT_DIR / f"Laporan_Gas_IPCL_{report_date.isoformat()}.xlsx",
            report_date, pgn, phe, nom, alloc, stock_mv, nom_cum,
        )

    if dry_run:
        return {
            "status": "dry_run",
            "report_date": report_date.isoformat(),
            "recap_version": recap_version,
            "targets": [{"chat_id": cid, "xlsx": inc} for cid, inc in targets],
            "xlsx_path": str(xlsx_path) if xlsx_path else None,
            "warnings": warnings,
            "text": text,
        }

    results = []
    for chat_id, include_xlsx in targets:
        if not force:
            already = db.execute(
                """SELECT id FROM gasbot_dispatch_log
                   WHERE report_date=%s AND target_chat=%s AND recap_version=%s AND status='terkirim' LIMIT 1""",
                (report_date, chat_id, recap_version),
            ).fetchone()
            if already:
                results.append({"chat_id": chat_id, "status": "skipped_already_sent"})
                continue
        try:
            resp = {"text": waha.send_text(chat_id, text)}
            if include_xlsx and xlsx_path:
                resp["file"] = waha.send_file(chat_id, xlsx_path, caption=f"Dashboard Gas IPCL {report_date:%d/%m/%Y}")
            db.execute(
                """INSERT INTO gasbot_dispatch_log
                   (report_date, target_chat, recap_version, status, payload_text, response_detail)
                   VALUES (%s, %s, %s, 'terkirim', %s, %s)""",
                (report_date, chat_id, recap_version, text, Jsonb(resp)),
            )
            results.append({"chat_id": chat_id, "xlsx": include_xlsx, "status": "terkirim"})
        except Exception as exc:
            db.execute(
                """INSERT INTO gasbot_dispatch_log
                   (report_date, target_chat, recap_version, status, payload_text, response_detail)
                   VALUES (%s, %s, %s, 'gagal', %s, %s)""",
                (report_date, chat_id, recap_version, text, Jsonb({"error": str(exc)})),
            )
            results.append({"chat_id": chat_id, "xlsx": include_xlsx, "status": "gagal", "error": str(exc)})

    return {
        "status": "dispatched",
        "report_date": report_date.isoformat(),
        "recap_version": recap_version,
        "warnings": warnings,
        "results": results,
    }
