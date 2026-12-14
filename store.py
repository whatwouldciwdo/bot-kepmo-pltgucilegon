"""Proses pesan masuk menjadi laporan berversi di PostgreSQL."""
from psycopg.types.json import Jsonb

from gas_parser import InvalidReport, UnknownReport, parse_report


def same_content(active, report):
    """True bila laporan baru identik dengan versi aktif (mis. pesan diteruskan ulang)."""
    return (active['metrics'] == report['metrics']
            and active['nomination_revision'] == report.get('nomination_revision'))


def _mark(db, message_id, status, report_id=None, error=None):
    db.execute("""UPDATE gasbot_messages SET status=%s, report_id=%s, parse_error=%s, processed_at=now()
        WHERE id=%s""", (status, report_id, error, message_id))


def save_report(db, message_id, report):
    """Simpan laporan sebagai versi baru bila isinya berbeda dari versi aktif."""
    key = (report['supplier'], report['report_date'])
    # Kunci per supplier+tanggal agar dua pesan bersamaan tidak membuat versi ganda.
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (':'.join(key),))
    active = db.execute("""SELECT id, version, metrics, nomination_revision FROM gasbot_reports
        WHERE supplier=%s AND report_date=%s AND is_active""", key).fetchone()
    if active and same_content(active, report):
        _mark(db, message_id, 'sama_dengan_aktif', active['id'])
        return {'status': 'sama_dengan_aktif', 'report_id': active['id'], 'version': active['version']}
    if active:
        db.execute("UPDATE gasbot_reports SET is_active=false WHERE id=%s", (active['id'],))
    version = active['version'] + 1 if active else 1
    row = db.execute("""INSERT INTO gasbot_reports
        (supplier, report_date, version, metrics, nomination_revision, source_message_id)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
        (*key, version, Jsonb(report['metrics']), report.get('nomination_revision'), message_id)).fetchone()
    _mark(db, message_id, 'diproses', row['id'])
    return {
        'status': 'diproses',
        'report_id': row['id'],
        'version': version,
        'supplier': report['supplier'],
        'report_date': report['report_date'],
    }


def process_message(db, message_id, body):
    """Parse isi pesan dan simpan hasilnya; pesan yang bukan laporan atau bermasalah ditandai."""
    if not isinstance(body, str) or not body.strip():
        _mark(db, message_id, 'bukan_laporan')
        return {'status': 'bukan_laporan'}
    try:
        report = parse_report(body)
    except UnknownReport:
        _mark(db, message_id, 'bukan_laporan')
        return {'status': 'bukan_laporan'}
    except InvalidReport as exc:
        _mark(db, message_id, 'perlu_cek', error=str(exc))
        return {'status': 'perlu_cek', 'error': str(exc)}
    return save_report(db, message_id, report)


def active_reports(db, report_date):
    rows = db.execute("""SELECT id, supplier, report_date, version, metrics, nomination_revision
        FROM gasbot_reports WHERE report_date=%s AND is_active""", (report_date,)).fetchall()
    return {r['supplier']: dict(r, report_date=r['report_date'].isoformat()) for r in rows}


def dashboard_snapshot(db, report_date):
    """Ambil ringkasan status flow harian, daftar error, pesan terbaru, dan log kirim."""
    counts = db.execute("""SELECT status, count(*)::int AS total, max(received_at) AS last_at
        FROM gasbot_messages GROUP BY status""").fetchall()
    by_status = {r['status']: r['total'] for r in counts}
    last_msg_at = max((r['last_at'] for r in counts if r['last_at']), default=None)

    reports = db.execute("""SELECT r.id, r.supplier, r.report_date, r.version, r.metrics,
            r.nomination_revision, m.received_at, m.sender
        FROM gasbot_reports r JOIN gasbot_messages m ON m.id = r.source_message_id
        WHERE r.report_date=%s AND r.is_active""", (report_date,)).fetchall()
    active = {r['supplier']: r for r in reports}

    stock = db.execute("""SELECT report_date, opening_bbtu, delta_bbtu, closing_bbtu, is_override, note, updated_at
        FROM gasbot_stock_ledger WHERE report_date <= %s ORDER BY report_date DESC LIMIT 1""",
        (report_date,)).fetchone()

    dispatches = db.execute("""SELECT id, report_date, target_chat, recap_version, status, created_at
        FROM gasbot_dispatch_log ORDER BY id DESC LIMIT 10""").fetchall()
    day_dispatches = [d for d in dispatches if d['report_date'] == report_date]

    errors = db.execute("""SELECT id, received_at, sender, parse_error,
            raw_event->'payload'->>'body' AS body
        FROM gasbot_messages WHERE status='perlu_cek' ORDER BY id DESC LIMIT 20""").fetchall()

    recent = db.execute("""SELECT id, received_at, sender, status, parse_error, report_id,
            left(coalesce(raw_event->'payload'->>'body', ''), 160) AS body_preview
        FROM gasbot_messages ORDER BY id DESC LIMIT 30""").fetchall()

    return {
        'report_date': report_date.isoformat(),
        'message_counts': {
            'total': sum(by_status.values()),
            'diproses': by_status.get('diproses', 0),
            'perlu_cek': by_status.get('perlu_cek', 0),
            'sama_dengan_aktif': by_status.get('sama_dengan_aktif', 0),
            'bukan_laporan': by_status.get('bukan_laporan', 0),
            'belum_diproses': by_status.get('belum_diproses', 0),
            'last_received_at': last_msg_at.isoformat() if last_msg_at else None,
        },
        'active_reports': active,
        'stock': stock,
        'day_dispatches': day_dispatches,
        'recent_dispatches': dispatches,
        'errors': errors,
        'recent_messages': recent,
    }
