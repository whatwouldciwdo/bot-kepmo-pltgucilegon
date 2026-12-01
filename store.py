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
    return {'status': 'diproses', 'report_id': row['id'], 'version': version}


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
