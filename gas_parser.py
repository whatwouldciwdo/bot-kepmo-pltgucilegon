"""Preview ketat untuk format PGN, PHE, nominasi P3BS, dan pemakaian HSD; tidak mengesahkan laporan."""
import re
from datetime import date, datetime
from decimal import Decimal

N = r'([0-9]+(?:\.[0-9]+)?|[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?)'
D = r'([0-9]{1,2} [A-Za-z]{3} [0-9]{4})'
MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
FULL_MONTHS = {
    'januari': 1, 'january': 1, 'februari': 2, 'february': 2, 'maret': 3, 'march': 3,
    'april': 4, 'mei': 5, 'may': 5, 'juni': 6, 'june': 6, 'juli': 7, 'july': 7,
    'agustus': 8, 'august': 8, 'september': 9, 'oktober': 10, 'october': 10,
    'november': 11, 'desember': 12, 'december': 12,
}


class UnknownReport(ValueError):
    """Pesan bukan laporan PGN/PHE/P3BS/HSD (mis. obrolan biasa)."""


class InvalidReport(ValueError):
    """Judul laporan dikenali, tetapi isinya tidak bisa diterima tanpa pemeriksaan."""


def en_date(s):
    day, month, year = s.lower().split()
    if month not in MONTHS:
        raise ValueError(f'Nama bulan tidak dikenali: {month}')
    return date(int(year), MONTHS.index(month) + 1, int(day))


def id_date(s):
    day, month, year = s.lower().split()
    if month not in FULL_MONTHS:
        raise ValueError(f'Nama bulan tidak dikenali: {month}')
    return date(int(year), FULL_MONTHS[month], int(day))


def parse_report(body):
    # WhatsApp memakai *...* untuk huruf tebal; tanda ini bukan bagian data.
    text = ' '.join(body.replace('*', ' ').split())
    pgn = re.match(r'(?:PGN )?Data Pemakaian Gas IP PLTGU Cilegon Tgl ', text, re.I)
    phe = re.match(r'(?:PHE )?Gas Sales Report ', text, re.I)
    p3bs = re.match(r'(?:Re-?\s*)?Nominasi PGN ', text, re.I)
    hsd = re.match(r'\d{2}/\d{2}/\d{4} REGU [A-Z0-9]+ ', text, re.I)
    if not (pgn or phe or p3bs or hsd):
        raise UnknownReport('Judul laporan tidak dikenali')
    try:
        if p3bs:
            return _parse_p3bs(body)
        if hsd:
            return _parse_hsd(text)
        return _parse_known(text, pgn, phe)
    except ValueError as exc:
        raise InvalidReport(str(exc)) from exc


def _parse_hsd(text):
    pattern = (rf'(\d{{2}}/\d{{2}}/\d{{4}}) (REGU [A-Z0-9]+) '
               rf'Aux\.?\s*Boiler\s*:\s*{N}\s*L '
               rf'Diesel\s+F\.?\s*fighting\s*:\s*{N}\s*L '
               rf'EDG\s*:\s*{N}\s*L')
    m = re.fullmatch(pattern, text, re.I)
    if not m:
        raise ValueError('Format laporan HSD berbeda dari contoh (tanggal, REGU, Aux.Boiler, Diesel F.fighting, EDG)')
    raw_date, regu, aux, ff, edg = m.groups()
    report_date = datetime.strptime(raw_date, '%d/%m/%Y').date()
    return dict(
        supplier='HSD',
        report_date=report_date.isoformat(),
        metrics={
            'regu': regu.upper(),
            'aux_boiler_l': aux.replace(',', ''),
            'fire_fighting_l': ff.replace(',', ''),
            'edg_l': edg.replace(',', ''),
        },
        status='draf',
    )


def _parse_p3bs(body):
    lines = [' '.join(ln.replace('*', ' ').split()) for ln in body.splitlines() if ln.strip()]
    head = re.fullmatch(r'(?:Re-?\s*)?Nominasi PGN (\d{1,2} [A-Za-z]+ \d{4})(?:\s*\((\d+)\))?', lines[0], re.I)
    if not head:
        raise ValueError('Format judul atau tanggal nominasi P3BS tidak dikenali')
    report_date = id_date(head.group(1))
    rev = int(head.group(2)) if head.group(2) else 0
    cl_pat = re.compile(rf'^CL\s*:\s*GSA\s+{N}\s*\+\s*swap\s+{N}\s*\+\s*stoc?k\s+{N}$', re.I)
    cl_matches = [m for ln in lines[1:] if (m := cl_pat.fullmatch(ln))]
    if len(cl_matches) != 1:
        raise ValueError('Baris nominasi CL tidak ditemukan atau lebih dari satu')
    gsa, swap, stock = (v.replace(',', '') for v in cl_matches[0].groups())
    return dict(
        supplier='P3BS',
        report_date=report_date.isoformat(),
        nomination_revision=rev,
        metrics={'gsa_bbtud': gsa, 'swap_bbtud': swap, 'stock_bbtud': stock},
        status='draf',
    )


def _parse_known(text, pgn, phe):
    if pgn:
        pattern = (rf'(\d{{2}}/\d{{2}}/\d{{4}}) {N} mmscf/d {N} bbtu/d {N} m³ '
                   rf'Rata² GHV\s*:\s*{N} BTU/SCF Akumulasi Bulanan Energy\s*:\s*{N} MMBTU '
                   rf'(?:Rev\s?(\d+)\.? )?Pengajuan Nominasi IP Cilegon Min {N} bbtud Max {N} bbtud')
        keys = 'flow_mmscfd energy_bbtud volume_m3 ghv_btu_scf monthly_energy_mmbtu nomination_min_bbtud nomination_max_bbtud'
    else:
        pattern = (rf'{D} Total Volume Daily\s*:\s*{N} MMSCF Cumulative Volume Monthly\s*:\s*{N} MMSCF '
                   rf'Total Energy Daily\s*:\s*{N} BBTU\s*/\s*{N} MMBTU Cumulative Energy Monthly\s*:\s*{N} BBTU '
                   rf'Average Energy Until {D}\s*:\s*{N} BBTUD Average GHV\s*:\s*{N} BTU/SCF Linepack\s*:\s*{N} psig')
        keys = 'daily_volume_mmscf monthly_volume_mmscf daily_energy_bbtu daily_energy_mmbtu monthly_energy_bbtu average_energy_bbtud ghv_btu_scf linepack_psig'
    match = re.fullmatch(pattern, text[(pgn or phe).end():], re.I)
    if not match:
        raise ValueError('Format kolom, angka, atau satuan berbeda dari contoh')
    raw_date, *values = match.groups()
    report_date = datetime.strptime(raw_date, '%d/%m/%Y').date() if pgn else en_date(raw_date)
    # Grup ke-6 adalah nomor revisi nominasi (PGN) atau tanggal "Average Energy Until" (PHE).
    extra = values.pop(5)
    metrics = dict(zip(keys.split(), (v.replace(',', '') for v in values)))
    if phe and Decimal(metrics['daily_energy_bbtu']) * 1000 != Decimal(metrics['daily_energy_mmbtu']):
        raise ValueError('Energi harian BBTU dan MMBTU tidak setara; perlu pemeriksaan')
    result = dict(supplier='PGN' if pgn else 'PHE', report_date=report_date.isoformat(), metrics=metrics, status='draf')
    if pgn:
        result['nomination_revision'] = int(extra) if extra else 0
    else:
        result['average_energy_until'] = en_date(extra).isoformat()
    return result
