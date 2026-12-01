"""Susun teks rekap gas UBP Cilegon dari laporan PGN dan PHE yang sudah diparse.

Aturan (dikonfirmasi operator 1-2 Des 2026, lihat PRD.MD):
- Realisasi PGN dibagi berurutan GSA -> Swap -> Stok; sisa setelah Swap menjadi Stok.
- Angka ditampilkan 3 desimal dengan pembulatan standar (ROUND_HALF_UP).
- Hari Minggu ditulis "Minggu"; TOP PGN dan TOP kum GSA = 0.
- Mutasi stok harian (pola UBP Priok):
    Real > (GSA + Swap) -> stok berkurang sebesar Real Stok Terpakai.
    Real <= (GSA + Swap) -> sisa nominasi Swap yang tidak terpakai menambah stok.
  Operator tetap dapat menimpa (override) saldo akhir dari Excel atribusi.
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

DAYS = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
MONTHS = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
          'Agustus', 'September', 'Oktober', 'November', 'Desember']
SEP = '----\u2010--------------'  # sama persis dengan rekap manual (ada tanda hubung U+2010)
ZERO = Decimal(0)


@dataclass(frozen=True)
class Nomination:
    gsa: Decimal
    swap: Decimal
    stock: Decimal

    @property
    def total(self):
        return self.gsa + self.swap + self.stock

    @classmethod
    def from_p3bs(cls, report):
        if report.get('supplier') != 'P3BS':
            raise ValueError('Laporan bukan nominasi P3BS')
        m = report['metrics']
        return cls(Decimal(m['gsa_bbtud']), Decimal(m['swap_bbtud']), Decimal(m['stock_bbtud']))


@dataclass(frozen=True)
class Allocation:
    gsa: Decimal
    swap: Decimal
    stock: Decimal
    over_nomination: bool


@dataclass(frozen=True)
class StockMovement:
    opening: Decimal
    used: Decimal
    added: Decimal
    delta: Decimal
    closing: Decimal


def allocate(real, nom):
    """Bagi realisasi PGN berurutan GSA -> Swap -> Stok."""
    if real < 0:
        raise ValueError('Realisasi PGN negatif')
    gsa = min(real, nom.gsa)
    swap = min(real - gsa, nom.swap)
    stock = real - gsa - swap
    return Allocation(gsa, swap, stock, over_nomination=real > nom.total)


def next_stock_available(prev_stock, real, nom):
    """Hitung mutasi dan saldo akhir stok PLN EPI (BBTU) sesuai aturan pola Priok."""
    a = allocate(real, nom)
    real_after_gsa = real - a.gsa
    if real_after_gsa > nom.swap:
        used = real_after_gsa - nom.swap
        added = ZERO
    else:
        used = ZERO
        added = nom.swap - real_after_gsa
    delta = added - used
    return StockMovement(opening=prev_stock, used=used, added=added, delta=delta, closing=prev_stock + delta)


def f3(value):
    return str(Decimal(value).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))


def f3_or_zero(value):
    return '0' if Decimal(value) == 0 else f3(value)


def indo_date(d):
    return f'{DAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}'


def build_recap(pgn, phe, nom, stock_available, nom_cum_swap,
                gsa_top=ZERO, gsa_cum=(ZERO, ZERO, ZERO)):
    """Kembalikan (teks rekap, peringatan). Error bila data tidak konsisten."""
    if pgn.get('supplier') != 'PGN' or phe.get('supplier') != 'PHE':
        raise ValueError('Butuh satu laporan PGN dan satu laporan PHE')
    if pgn['report_date'] != phe['report_date']:
        raise ValueError(f"Tanggal PGN {pgn['report_date']} dan PHE {phe['report_date']} berbeda")
    m, p = pgn['metrics'], phe['metrics']
    if Decimal(m['nomination_max_bbtud']) != nom.total:
        raise ValueError(f"Max nominasi PGN {m['nomination_max_bbtud']} berbeda dengan total nominasi {nom.total}")
    d = date.fromisoformat(pgn['report_date'])
    real = Decimal(m['energy_bbtud'])
    a = allocate(real, nom)
    warnings = ['Realisasi PGN melebihi total nominasi; periksa renominasi'] if a.over_nomination else []
    gsa_line = f'{f3_or_zero(nom.gsa)} bbtud/ {f3_or_zero(a.gsa)} bbtud / {f3_or_zero(gsa_top)} bbtud'
    lines = [
        '*Laporan Pemakaian Gas PT PLN INDONESIA POWER UBP CILEGON*',
        indo_date(d),
        SEP,
        '~GSA PGN :',
        'Nom PGN/ Real PGN/ TOP PGN :',
        gsa_line,
        '~SWAP LNG',
        'Nom SWAP LNG / Real SWAP LNG',
        f'{f3(nom.swap)} bbtud / {f3(a.swap)} bbtud',
        '~STOCK PLN EPI',
        'Nominasi Stock / Real Stock',
        f'{f3(nom.stock)} bbtud / {f3_or_zero(a.stock)} bbtud',
        'Stock PLN EPI yang tersedia',
        f'{f3(stock_available)} bbtu ({d:%d/%m/%Y}) ',
        SEP,
        f'Total (Swap + Stock PLN EPI) : {f3(a.swap + a.stock)} bbtud',
        f"Rata² GHV : {f3(m['ghv_btu_scf'])} btu/scf",
        SEP,
        'KUMULATIF',
        '~ Nom kum GSA PGN / Real kum GSA PGN / TOP kum GSA PGN :',
        ' bbtu/ '.join(f3_or_zero(v) for v in gsa_cum) + ' bbtu',
        '~Nom Kum Swap LNG/Real Kum Swap LNG :',
        f"{f3(nom_cum_swap)} bbtu / {f3(Decimal(m['monthly_energy_mmbtu']) / 1000)} bbtu",
        SEP,
        'PHE OSES :',
        f"Daily : {f3(p['daily_energy_bbtu'])} bbtud",
        f"Flow : {f3(p['daily_volume_mmscf'])} mmscf",
        f"Total : {f3(p['monthly_energy_bbtu'])} bbtu",
        f"Rerata Bulanan : {f3(p['average_energy_bbtud'])} bbtu",
        f"Linepack : {p['linepack_psig']} Psig",
        SEP,
        'Keterangan : Jumlah Stock menyesuaikan Atribusi dari PGN',
        SEP,
        'Terimakasih.',
        '',
        '*Energy Primer*',
        '*UBP CILEGON*',
    ]
    if nom.gsa > 0 or nom.stock > 0 or a.stock > 0:
        warnings.append('Real Kum Swap diambil dari akumulasi PGN total; belum dikoreksi untuk GSA/Stok')
    return '\n'.join(lines), warnings
