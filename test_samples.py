"""Uji dengan pesan WhatsApp asli (PGN, PHE, P3BS) dan rekap 28-30 Nov 2026 (folder fixtures/)."""
import unittest
from decimal import Decimal
from pathlib import Path

from gas_parser import parse_report
from hsd_recap import build_hsd_recap, hsd_daily_total
from recap import Nomination, allocate, build_recap, next_stock_available

FIX = Path(__file__).parent / 'fixtures'
DAYS = {
    '2026-11-28': dict(swap='25', rev=3, stock_available='23.866', nom_cum_swap='774'),
    '2026-11-29': dict(swap='29', rev=0, stock_available='23.926', nom_cum_swap='803'),
    '2026-11-30': dict(swap='29', rev=1, stock_available='23.986', nom_cum_swap='832'),
}
# Koreksi operator untuk angka salah format pada pesan PGN 28 Nov.
PGN_FIX = {'2026-11-28': ('760,539263000', '760,539.263000')}


def read(name):
    return (FIX / name).read_text(encoding='utf-8')


def pgn(day):
    text = read(f'pgn_{day}.txt')
    if day in PGN_FIX:
        text = text.replace(*PGN_FIX[day])
    return parse_report(text)


class RealMessageTest(unittest.TestCase):
    def test_all_real_messages_parse(self):
        for day, cfg in DAYS.items():
            with self.subTest(day=day):
                self.assertEqual(pgn(day)['report_date'], day)
                self.assertEqual(parse_report(read(f'phe_{day}.txt'))['report_date'], day)
                p3 = parse_report(read(f'p3bs_{day}.txt'))
                self.assertEqual((p3['supplier'], p3['report_date'], p3['nomination_revision']),
                                 ('P3BS', day, cfg['rev']))
                self.assertEqual(p3['metrics']['swap_bbtud'], cfg['swap'])

    def test_malformed_number_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_report(read('pgn_2026-11-28.txt'))

    def test_nomination_revision(self):
        self.assertEqual(pgn('2026-11-28')['nomination_revision'], 1)
        self.assertEqual(pgn('2026-11-29')['nomination_revision'], 0)

    def test_hsd_message_parse_and_recap(self):
        hsd = parse_report(read('hsd_2026-12-09.txt'))
        self.assertEqual((hsd['supplier'], hsd['report_date']), ('HSD', '2026-12-09'))
        self.assertEqual(hsd['metrics'], {'regu': 'REGU A', 'aux_boiler_l': '0', 'fire_fighting_l': '3', 'edg_l': '0'})
        self.assertEqual(hsd_daily_total(hsd), Decimal(3))
        text, summary = build_hsd_recap(hsd, monthly_cum_l=Decimal(3), yearly_cum_l=Decimal(18057),
                                        effective_volume_l=Decimal('1110233.08'))
        self.assertIn('Tanggal laporan: Rabu, 9 Desember 2026', text)
        self.assertIn('Diesel Fire Fighting Pump: 3.00 L', text)
        self.assertIn('Pemakaian kumulatif Desember 2026: 3.00 L', text)
        self.assertIn('Total pemakaian tahun 2026: 18,057.00 L', text)
        self.assertIn('Total volume efektif per tanggal laporan: 1,110,233.08 L', text)
        self.assertEqual(summary['hop_days'], '83.50')


class RecapTest(unittest.TestCase):
    def test_matches_manual_recap_with_confirmed_rules(self):
        for day, cfg in DAYS.items():
            with self.subTest(day=day):
                nom = Nomination.from_p3bs(parse_report(read(f'p3bs_{day}.txt')))
                text, warnings = build_recap(pgn(day), parse_report(read(f'phe_{day}.txt')), nom,
                                             Decimal(cfg['stock_available']), Decimal(cfg['nom_cum_swap']))
                manual = read(f'rekap_{day}.txt').rstrip('\n')
                # Penyesuaian yang dikonfirmasi operator 2 Des 2026:
                # 1) Hari Minggu ditulis "Minggu" (bukan "Ahad").
                # 2) Pembulatan 3 desimal (ROUND_HALF_UP), bukan dipotong.
                # 3) Satuan Total konsisten "bbtud".
                manual = manual.replace('Ahad, 29 November 2026', 'Minggu, 29 November 2026')
                manual = manual.replace('Stock PLN EPI) : 27.890 bbtu\n', 'Stock PLN EPI) : 27.890 bbtud\n')
                manual = manual.replace('29.000 bbtud / 28.287 bbtud', '29.000 bbtud / 28.288 bbtud')
                manual = manual.replace('Stock PLN EPI) : 28.287 bbtu\n', 'Stock PLN EPI) : 28.288 bbtud\n')
                manual = manual.replace('832.000 bbtu / 816.716 bbtu', '832.000 bbtu / 816.717 bbtu')
                self.assertEqual(text, manual)
                self.assertEqual(warnings, [])

    def test_stock_formula_priok_examples(self):
        # 28 Nov: Real > Swap -> stok berkurang
        m28 = next_stock_available(Decimal('44.557'), Decimal('22.719'), Nomination(Decimal(0), Decimal(18), Decimal(6)))
        self.assertEqual((m28.used, m28.added, m28.closing), (Decimal('4.719'), Decimal(0), Decimal('39.838')))
        # 29 Nov: Real < Swap -> sisa nominasi Swap menambah stok
        m29 = next_stock_available(m28.closing, Decimal('18.797'), Nomination(Decimal(0), Decimal(21), Decimal(0)))
        self.assertEqual((m29.used, m29.added, m29.closing), (Decimal(0), Decimal('2.203'), Decimal('42.041')))
        # 30 Nov: Real > Swap -> stok berkurang
        m30 = next_stock_available(m29.closing, Decimal('24.262'), Nomination(Decimal(0), Decimal(20), Decimal(5)))
        self.assertEqual((m30.used, m30.added, m30.closing), (Decimal('4.262'), Decimal(0), Decimal('37.779')))

    def test_allocation_order_and_gsa_top_zero(self):
        nom = Nomination(Decimal(0), Decimal(32), Decimal(3))
        a = allocate(Decimal('34.106273'), nom)  # workbook 24 Nov
        self.assertEqual((a.swap, a.stock), (Decimal(32), Decimal('2.106273')))
        a = allocate(Decimal(30), nom)
        self.assertEqual((a.swap, a.stock, a.over_nomination), (Decimal(30), Decimal(0), False))
        a = allocate(Decimal(37), Nomination(Decimal(5), Decimal(25), Decimal(5)))
        self.assertEqual((a.gsa, a.swap, a.stock, a.over_nomination), (5, 25, 7, True))
        # GSA > 0 kini diterima dengan TOP PGN = 0.
        day = '2026-11-30'
        text, warnings = build_recap(pgn(day), parse_report(read(f'phe_{day}.txt')),
                                     Nomination(Decimal(4), Decimal(25), Decimal(0)), Decimal('27.077'), Decimal(832))
        self.assertIn('4.000 bbtud/ 4.000 bbtud / 0 bbtud', text)
        self.assertTrue(warnings)

    def test_rejects_inconsistent_input(self):
        day = '2026-11-30'
        p, h = pgn(day), parse_report(read(f'phe_{day}.txt'))
        with self.assertRaises(ValueError):  # Max PGN 29 != total nominasi 30
            build_recap(p, h, Nomination(Decimal(0), Decimal(30), Decimal(0)), Decimal(1), Decimal(1))
        with self.assertRaises(ValueError):  # tanggal berbeda
            build_recap(p, parse_report(read('phe_2026-11-29.txt')), Nomination(Decimal(0), Decimal(29), Decimal(0)), Decimal(1), Decimal(1))


if __name__ == '__main__':
    unittest.main()
