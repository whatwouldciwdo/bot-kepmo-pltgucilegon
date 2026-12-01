import unittest
from gas_parser import parse_report

PGN = '''Data Pemakaian Gas IP PLTGU Cilegon
Tgl 30/11/2026
26.344492 mmscf/d
28.287548 bbtu/d
745,992.23553 m³
Rata² GHV : 1073.744 BTU/SCF
Akumulasi Bulanan Energy :
 816,716.813000 MMBTU
Pengajuan Nominasi IP Cilegon
Min 00.00 bbtud
Max 29.00 bbtud'''
PHE = '''Gas Sales Report 30 Nov 2026

Total Volume Daily : 6.199 MMSCF
Cumulative Volume Monthly : 182.133 MMSCF

Total Energy Daily : 7.396 BBTU / 7,396 MMBTU
Cumulative Energy Monthly : 217.426 BBTU
Average Energy Until 30 Nov 2026 : 7.248 BBTUD

Average GHV : 1,193.14 BTU/SCF
Linepack : 730.5 psig'''


class ParserTest(unittest.TestCase):
    def test_pgn(self):
        report = parse_report(PGN)
        self.assertEqual(report['report_date'], '2026-11-30')
        self.assertEqual(report['metrics']['volume_m3'], '745992.23553')
        self.assertEqual(report['metrics']['monthly_energy_mmbtu'], '816716.813000')

    def test_phe(self):
        report = parse_report(PHE)
        self.assertEqual(report['average_energy_until'], '2026-11-30')
        self.assertEqual(report['metrics']['daily_energy_mmbtu'], '7396')
        self.assertEqual(report['metrics']['linepack_psig'], '730.5')

    def test_invalid(self):
        for text in (PHE.replace('7,396', '7,395'), PGN.replace('745,992', '745,99'), PHE.replace('psig', 'bar'), PGN.replace('30/11', '31/11')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_report(text)