"""Isi salinan workbook Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx tanpa mengubah template."""
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

DEFAULT_TEMPLATE = Path(__file__).parent / "Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx"


def _as_date(val):
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return None


def _find_or_append_row(ws, target_date, start_row=5):
    for row_idx in range(start_row, ws.max_row + 1):
        val = _as_date(ws.cell(row=row_idx, column=1).value)
        if val == target_date:
            return row_idx
        if val is None and ws.cell(row=row_idx, column=2).value is None:
            return row_idx
    return ws.max_row + 1


def write_dashboard_workbook(out_path, report_date, pgn, phe, nom, alloc, stock_mv,
                             nom_cum_swap, template_path=DEFAULT_TEMPLATE):
    """Tulis data PGN, PHE, dan mutasi stok ke salinan workbook dashboard; kembalikan Path output."""
    import openpyxl

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.load_workbook(template_path)

    # 1. INPUT PGN (kolom A-R, baris mulai 5)
    ws_pgn = wb["INPUT PGN"]
    r_pgn = _find_or_append_row(ws_pgn, report_date, start_row=5)
    m = pgn["metrics"]
    real_cum_swap = Decimal(m["monthly_energy_mmbtu"]) / Decimal(1000)
    pgn_vals = [
        report_date,
        float(m["flow_mmscfd"]),
        float(m["energy_bbtud"]),
        float(m["volume_m3"]),
        float(m["ghv_btu_scf"]),
        float(m["monthly_energy_mmbtu"]),
        float(nom.gsa),
        float(alloc.gsa),
        0.0,  # TOP GSA = 0 (konfirmasi operator)
        float(nom.swap),
        float(alloc.swap),
        float(nom.stock),
        float(stock_mv.closing),
        float(m["nomination_min_bbtud"]),
        float(m["nomination_max_bbtud"]),
        float(nom_cum_swap),
        float(real_cum_swap),
        f"Auto GASBOT (PGN v{pgn.get('version', 1)})",
    ]
    for col, val in enumerate(pgn_vals, start=1):
        cell = ws_pgn.cell(row=r_pgn, column=col, value=val)
        if col == 1:
            cell.number_format = "dd/mm/yyyy"

    # 2. INPUT PHE (kolom A-I, baris mulai 5)
    ws_phe = wb["INPUT PHE"]
    r_phe = _find_or_append_row(ws_phe, report_date, start_row=5)
    p = phe["metrics"]
    phe_vals = [
        report_date,
        float(p["daily_volume_mmscf"]),
        float(p["monthly_volume_mmscf"]),
        float(p["daily_energy_bbtu"]),
        float(p["monthly_energy_bbtu"]),
        float(p["average_energy_bbtud"]),
        float(p["ghv_btu_scf"]),
        float(p["linepack_psig"]),
        f"Auto GASBOT (PHE v{phe.get('version', 1)})",
    ]
    for col, val in enumerate(phe_vals, start=1):
        cell = ws_phe.cell(row=r_phe, column=col, value=val)
        if col == 1:
            cell.number_format = "dd/mm/yyyy"

    # 3. STOCK HARIAN (kolom F = Mutasi Manual MMBTU, H = Override Saldo Akhir MMBTU)
    if "STOCK HARIAN" in wb.sheetnames:
        ws_st = wb["STOCK HARIAN"]
        for row_idx in range(5, ws_st.max_row + 1):
            if _as_date(ws_st.cell(row=row_idx, column=1).value) == report_date:
                ws_st.cell(row=row_idx, column=6, value=float(stock_mv.delta * Decimal(1000)))
                ws_st.cell(row=row_idx, column=8, value=float(stock_mv.closing * Decimal(1000)))
                break

    wb.save(out)
    return out
