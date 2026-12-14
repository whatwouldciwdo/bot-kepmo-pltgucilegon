"""Uji logika webhook -> parser -> versi laporan dan pratinjau rekap tanpa PostgreSQL.

FakeDB hanya meniru query yang dipakai store.py; uji SQL sebenarnya tetap lewat smoke.ps1.
"""
import os
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

import dispatcher
import main
from store import process_message

FIX = Path(__file__).parent / 'fixtures'


def read(name):
    return (FIX / name).read_text(encoding='utf-8')


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class FakeDB:
    def __init__(self):
        self.reports, self.messages = [], {}

    def execute(self, sql, params=()):
        sql = ' '.join(sql.split())
        if sql.startswith('SELECT pg_advisory_xact_lock'):
            return Result([])
        if sql.startswith('UPDATE gasbot_messages'):
            status, report_id, error, mid = params
            self.messages[mid] = dict(status=status, report_id=report_id, parse_error=error)
            return Result([])
        if sql.startswith('SELECT id, version, metrics, nomination_revision FROM gasbot_reports'):
            sup, day = params
            return Result([r for r in self.reports if (r['supplier'], r['report_date']) == (sup, day) and r['is_active']])
        if sql.startswith('UPDATE gasbot_reports SET is_active=false'):
            next(r for r in self.reports if r['id'] == params[0])['is_active'] = False
            return Result([])
        if sql.startswith('INSERT INTO gasbot_reports'):
            sup, day, version, metrics, rev, mid = params
            row = dict(id=len(self.reports) + 1, supplier=sup, report_date=day, version=version,
                       metrics=metrics.obj, nomination_revision=rev, is_active=True)
            self.reports.append(row)
            return Result([row])
        raise AssertionError(f'Query tidak dikenal: {sql}')


class ProcessMessageTest(unittest.TestCase):
    def setUp(self):
        self.db = FakeDB()

    def test_versioning(self):
        body = read('pgn_2026-11-29.txt')
        out1 = process_message(self.db, 1, body)
        self.assertEqual((out1['status'], out1['report_id'], out1['version'], out1['supplier'], out1['report_date']),
                         ('diproses', 1, 1, 'PGN', '2026-11-29'))
        # Pesan sama diteruskan ulang: tidak membuat versi baru.
        self.assertEqual(process_message(self.db, 2, body)['status'], 'sama_dengan_aktif')
        # Revisi angka: versi 2 aktif, versi 1 tetap ada sebagai riwayat.
        out = process_message(self.db, 3, body.replace('27.890002', '27.900000'))
        self.assertEqual((out['status'], out['version']), ('diproses', 2))
        self.assertEqual([r['is_active'] for r in self.db.reports], [False, True])
        self.assertEqual(self.db.messages[3]['report_id'], 2)

    def test_p3bs_versioning(self):
        body = read('p3bs_2026-11-29.txt')
        out1 = process_message(self.db, 10, body)
        self.assertEqual((out1['status'], out1['version']), ('diproses', 1))
        # Renominasi pada tanggal sama -> versi 2 aktif
        out2 = process_message(self.db, 11, body.replace('Nominasi PGN 29 November 2026', 'Re-Nominasi PGN 29 November 2026(1)').replace('CL : GSA 0 + swap 29 + stok 0', 'CL : GSA 0 + swap 27 + stok 2'))
        self.assertEqual((out2['status'], out2['version']), ('diproses', 2))
        self.assertEqual(self.db.reports[-1]['supplier'], 'P3BS')
        self.assertEqual(self.db.reports[-1]['nomination_revision'], 1)

    def test_non_report_and_invalid(self):
        self.assertEqual(process_message(self.db, 1, 'Selamat pagi')['status'], 'bukan_laporan')
        self.assertEqual(process_message(self.db, 2, None)['status'], 'bukan_laporan')
        out = process_message(self.db, 3, read('pgn_2026-11-28.txt'))  # angka 760,539263000
        self.assertEqual(out['status'], 'perlu_cek')
        self.assertTrue(self.db.messages[3]['parse_error'])
        self.assertEqual(self.db.reports, [])


class WebhookFilterTest(unittest.TestCase):
    def test_sender_not_allowed_is_ignored_without_db(self):
        event = {'event': 'message', 'session': 's', 'payload': {'id': 'x', 'from': 'lain@g.us', 'body': 'hai'}}
        with mock.patch.dict(os.environ, {'GASBOT_ALLOWED_CHATS': 'pgn@g.us, phe@g.us'}), \
                mock.patch.object(main, 'connect', side_effect=AssertionError('DB tidak boleh dipakai')):
            self.assertEqual(main.receive(event), {'result': 'ignored'})


class RecapPreviewTest(unittest.TestCase):
    def request(self, **kw):
        base = dict(pgn_body=read('pgn_2026-11-30.txt'), phe_body=read('phe_2026-11-30.txt'),
                    nomination={'swap': '29'}, stock_available='23.986', nom_cum_swap='832')
        return main.RecapRequest(**{**base, **kw})

    def test_from_text(self):
        out = main.recap_preview(self.request())
        self.assertIn('29.000 bbtud / 28.288 bbtud', out['text'])
        self.assertEqual(out['warnings'], [])

    def test_from_p3bs_and_prev_stock(self):
        req = main.RecapRequest(
            pgn_body=read('pgn_2026-11-30.txt'),
            phe_body=read('phe_2026-11-30.txt'),
            p3bs_body=read('p3bs_2026-11-30.txt'),
            prev_stock_available=Decimal('27.077'),
            nom_cum_swap=Decimal(832),
        )
        out = main.recap_preview(req)
        # 27.077 + (29 - 28.287548) = 27.789452 -> 27.789
        self.assertIn('27.789 bbtu (30/11/2026)', out['text'])
        self.assertEqual(out['sources']['P3BS'], 'teks')

    def test_from_database(self):
        found = {s: dict(id=i, version=1, supplier=s, report_date='2026-11-30',
                         metrics=main.parse_report(read(f'{s.lower()}_2026-11-30.txt'))['metrics'])
                 for i, s in enumerate(('PGN', 'PHE'), 1)}
        with mock.patch.object(main, 'connect', mock.MagicMock()), \
                mock.patch.object(main, 'active_reports', return_value=found):
            out = main.recap_preview(self.request(pgn_body=None, phe_body=None, report_date=date(2026, 11, 30)))
        self.assertEqual(out['text'], main.build_recap(found['PGN'], found['PHE'],
                         main.Nomination(Decimal(0), Decimal(29), Decimal(0)), Decimal('23.986'), Decimal(832))[0])
        self.assertEqual(out['sources']['PGN'], {'report_id': 1, 'version': 1})

    def test_missing_report_and_bad_input(self):
        with mock.patch.object(main, 'connect', mock.MagicMock()), \
                mock.patch.object(main, 'active_reports', return_value={}):
            with self.assertRaises(HTTPException) as ctx:
                main.recap_preview(self.request(pgn_body=None, phe_body=None, report_date=date(2026, 11, 30)))
        self.assertEqual(ctx.exception.status_code, 409)
        with self.assertRaises(HTTPException) as ctx:
            main.recap_preview(self.request(nomination={'swap': '30'}))  # Max PGN 29
        self.assertEqual(ctx.exception.status_code, 422)

    def test_preview_page(self):
        html = main.preview_page()
        self.assertIn('/recap/preview', html)
        self.assertIn('X-API-Key', html)

    def test_health_and_waha_groups(self):
        self.assertEqual(main.health(), {'status': 'ok'})
        sample = [
            {'id': '1203630001@g.us', 'name': 'TEST - Laporan PGN'},
            {'id': '628123456@c.us', 'name': 'Chat Pribadi'},
            {'id': {'_serialized': '1203630002@g.us'}, 'subject': 'TEST - Laporan PHE'},
        ]
        with mock.patch.dict(os.environ, {'WHATSAPP_API_URL': 'http://waha:3010', 'WAHA_SESSION': 'bot-kepmo'}), \
                mock.patch.object(main.waha, '_call', return_value=sample):
            groups = main.waha_groups()
        self.assertEqual(groups, [
            {'id': '1203630001@g.us', 'name': 'TEST - Laporan PGN'},
            {'id': '1203630002@g.us', 'name': 'TEST - Laporan PHE'},
        ])

    def test_dashboard_page_and_status(self):
        html = main.dashboard_page()
        self.assertIn('/dashboard/status', html)
        self.assertIn('X-API-Key', html)
        fake_snap = {
            'report_date': '2026-11-30',
            'message_counts': {'total': 5, 'diproses': 4, 'perlu_cek': 1},
            'active_reports': {
                'PGN': {'supplier': 'PGN', 'metrics': {'nomination_max_bbtud': '29.00'}},
                'P3BS': {'supplier': 'P3BS', 'metrics': {'gsa_bbtud': '0', 'swap_bbtud': '25', 'stock_bbtud': '0'}},
            },
            'stock': None, 'day_dispatches': [], 'recent_dispatches': [], 'errors': [], 'recent_messages': [],
        }
        with mock.patch.object(main, 'connect', mock.MagicMock()), \
                mock.patch.object(main, 'dashboard_snapshot', return_value=fake_snap), \
                mock.patch.object(main.waha, 'session_status', return_value={'ok': True, 'session': 'bot-kepmo', 'status': 'WORKING', 'error': None}):
            out = main.dashboard_status(date(2026, 11, 30))
        self.assertTrue(out['connections']['postgres']['ok'])
        self.assertTrue(out['connections']['waha']['ok'])
        self.assertEqual(len(out['flow_warnings']), 1)  # Max PGN 29 != P3BS 25

    def test_dashboard_status_handles_db_down(self):
        with mock.patch.object(main, 'connect', side_effect=RuntimeError('connection refused')), \
                mock.patch.object(main.waha, 'session_status', return_value={'ok': False, 'session': 'bot-kepmo', 'status': 'ERROR', 'error': 'timeout'}):
            out = main.dashboard_status(date(2026, 11, 30))
        self.assertFalse(out['connections']['postgres']['ok'])
        self.assertIn('connection refused', out['connections']['postgres']['error'])
        self.assertFalse(out['connections']['waha']['ok'])


class DispatcherTest(unittest.TestCase):
    def test_output_targets_dedup_and_modes(self):
        env = {
            'GASBOT_OUTPUT_GAS_CHATS': 'g1@g.us, g2@g.us',
            'GASBOT_OUTPUT_GAS_XLSX_CHATS': 'g2@g.us, g3@g.us',
        }
        with mock.patch.dict(os.environ, env):
            self.assertEqual(dispatcher.output_targets(), [
                ('g1@g.us', False),
                ('g2@g.us', True),
                ('g3@g.us', True),
            ])

    def test_dispatch_incomplete_does_not_send(self):
        with mock.patch.object(dispatcher, 'active_reports', return_value={'PGN': {}}), \
                mock.patch.object(dispatcher.waha, 'send_text', side_effect=AssertionError('tidak boleh kirim')):
            res = dispatcher.dispatch_recap(mock.MagicMock(), date(2026, 11, 30))
        self.assertEqual(res['status'], 'incomplete')
        self.assertEqual(res['missing'], ['PHE', 'P3BS'])

    def test_dispatch_sends_text_and_xlsx_and_skips_duplicate(self):
        found = {
            'PGN': dict(id=1, version=1, supplier='PGN', report_date='2026-11-30',
                        metrics=main.parse_report(read('pgn_2026-11-30.txt'))['metrics']),
            'PHE': dict(id=2, version=1, supplier='PHE', report_date='2026-11-30',
                        metrics=main.parse_report(read('phe_2026-11-30.txt'))['metrics']),
            'P3BS': dict(id=3, version=1, supplier='P3BS', report_date='2026-11-30',
                         metrics=main.parse_report(read('p3bs_2026-11-30.txt'))['metrics']),
        }
        sent_log = set()

        class DispatchDB:
            def execute(self, sql, params=()):
                s = ' '.join(sql.split())
                if 'FROM gasbot_dispatch_log' in s:
                    return Result([{'id': 99}] if params[:3] in sent_log else [])
                if 'INSERT INTO gasbot_dispatch_log' in s:
                    sent_log.add(params[:3])
                    return Result([])
                return Result([])

        env = {'GASBOT_OUTPUT_GAS_CHATS': 'text@g.us', 'GASBOT_OUTPUT_GAS_XLSX_CHATS': 'xlsx@g.us'}
        mv = dispatcher.StockMovement(Decimal('27.077'), Decimal(0), Decimal('0.712'), Decimal('0.712'), Decimal('27.789'))
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(dispatcher, 'active_reports', return_value=found), \
                mock.patch.object(dispatcher, 'resolve_stock', return_value=mv), \
                mock.patch.object(dispatcher, 'resolve_nom_cum_swap', return_value=Decimal(832)), \
                mock.patch.object(dispatcher, 'write_dashboard_workbook', return_value=Path('dummy.xlsx')), \
                mock.patch.object(dispatcher.waha, 'send_text', return_value={'id': 'm1'}) as m_txt, \
                mock.patch.object(dispatcher.waha, 'send_file', return_value={'id': 'f1'}) as m_file:
            db = DispatchDB()
            res1 = dispatcher.dispatch_recap(db, date(2026, 11, 30))
            res2 = dispatcher.dispatch_recap(db, date(2026, 11, 30))
        self.assertEqual([r['status'] for r in res1['results']], ['terkirim', 'terkirim'])
        self.assertEqual(m_txt.call_count, 2)
        self.assertEqual(m_file.call_count, 1)  # hanya grup xlsx@g.us yang dapat file
        self.assertEqual([r['status'] for r in res2['results']], ['skipped_already_sent', 'skipped_already_sent'])

    def test_dispatch_hsd_sends_once_and_skips_duplicate(self):
        hsd = dict(id=9, version=1, **main.parse_report(read('hsd_2026-12-09.txt')))
        sent_log = set()

        class HsdDB:
            def execute(self, sql, params=()):
                s = ' '.join(sql.split())
                if 'FROM gasbot_dispatch_log' in s:
                    return Result([{'id': 55}] if params[:3] in sent_log else [])
                if 'INSERT INTO gasbot_dispatch_log' in s:
                    sent_log.add(params[:3])
                    return Result([])
                return Result([])

        with mock.patch.dict(os.environ, {'GASBOT_OUTPUT_HSD_CHATS': 'hsd_out@g.us'}), \
                mock.patch.object(dispatcher, 'active_reports', return_value={'HSD': hsd}), \
                mock.patch.object(dispatcher, 'resolve_hsd_ledger', return_value=Decimal('1110233.08')), \
                mock.patch.object(dispatcher, 'resolve_hsd_cumulatives', return_value=(Decimal(3), Decimal(18057), Decimal(0))), \
                mock.patch.object(dispatcher.waha, 'send_text', return_value={'id': 'h1'}) as m_txt:
            db = HsdDB()
            r1 = dispatcher.dispatch_hsd(db, date(2026, 12, 9))
            r2 = dispatcher.dispatch_hsd(db, date(2026, 12, 9))
        self.assertEqual(r1['results'], [{'chat_id': 'hsd_out@g.us', 'status': 'terkirim'}])
        self.assertEqual(r2['results'], [{'chat_id': 'hsd_out@g.us', 'status': 'skipped_already_sent'}])
        self.assertEqual(m_txt.call_count, 1)

    def test_webhook_auto_dispatches_hsd(self):
        event = {
            'event': 'message', 'session': 'bot-kepmo',
            'payload': {'id': 'hsd-1', 'from': 'hsd_in@g.us', 'body': read('hsd_2026-12-09.txt'), 'fromMe': False},
        }
        fake_conn = mock.MagicMock()
        fake_conn.__enter__.return_value.execute.return_value.fetchone.return_value = {'id': 42}
        outcome = {'status': 'diproses', 'report_id': 7, 'version': 1, 'supplier': 'HSD', 'report_date': '2026-12-09'}
        env = {'GASBOT_ALLOWED_CHATS': 'hsd_in@g.us', 'GASBOT_OUTPUT_HSD_CHATS': 'hsd_out@g.us'}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(main, 'connect', return_value=fake_conn), \
                mock.patch.object(main, 'process_message', return_value=outcome), \
                mock.patch.object(main, 'dispatch_hsd', return_value={'status': 'dispatched'}) as m_disp:
            res = main.receive(event)
        m_disp.assert_called_once_with(fake_conn.__enter__.return_value, date(2026, 12, 9))
        self.assertEqual(res['hsd_dispatch'], {'status': 'dispatched'})


if __name__ == '__main__':
    unittest.main()
