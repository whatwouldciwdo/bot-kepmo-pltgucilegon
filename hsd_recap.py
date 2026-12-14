"""Susun teks laporan WhatsApp HSD sesuai Sheet1!A44 pada Laporan HSD dan WA HSD - Disederhanakan.xlsx."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from recap import DAYS, MONTHS

ASSUMED_DAILY_L = Decimal("13296.00")
SEP = "-" * 40

# Snapshot pengukuran tangki 1 November 2026 (baris 55-57 Excel HSD)
DEFAULT_TANK_SNAPSHOT = {
    "date_label": "1 November 2026",
    "storage": dict(fisik="1694353.48", dead="691655.70", efektif="1002697.78", ullage="11687868.12"),
    "receiving": dict(fisik="133869.00", dead="43467.40", efektif="90401.60", ullage="161906.40"),
    "aux_boiler": dict(fisik="17852.70", dead="400.00", efektif="17452.70", ullage="9073.30"),
}


def f2(value):
    val = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{val:,.2f}"


def hsd_daily_total(hsd_report):
    m = hsd_report["metrics"]
    return Decimal(m["aux_boiler_l"]) + Decimal(m["fire_fighting_l"]) + Decimal(m["edg_l"])


def build_hsd_recap(hsd_report, monthly_cum_l, yearly_cum_l, effective_volume_l,
                    receipt_today_l=Decimal(0), receipt_monthly_l=Decimal(0),
                    assumed_daily_l=ASSUMED_DAILY_L, tanks=DEFAULT_TANK_SNAPSHOT):
    """Hasilkan teks WhatsApp Laporan Pemakaian HSD siap kirim."""
    if hsd_report.get("supplier") != "HSD":
        raise ValueError("Laporan bukan format HSD")
    d = date.fromisoformat(hsd_report["report_date"])
    m = hsd_report["metrics"]
    month_name = MONTHS[d.month - 1]
    day_label = f"{DAYS[d.weekday()]}, {d.day} {month_name} {d.year}"
    eff = Decimal(effective_volume_l)
    hop = (eff / Decimal(assumed_daily_l)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    st, rc, ab = tanks["storage"], tanks["receiving"], tanks["aux_boiler"]

    lines = [
        "Assalamu\u2019alaikum wr. wb.",
        "Selamat Pagi",
        "Laporan Pemakaian HSD",
        "PT PLN Indonesia Power UBP Cilegon",
        f"Tanggal laporan: {day_label}",
        "Pemakaian HSD:",
        f"Auxiliary Boiler: {f2(m['aux_boiler_l'])} L",
        f"Diesel Fire Fighting Pump: {f2(m['fire_fighting_l'])} L",
        f"Emergency Diesel Generator: {f2(m['edg_l'])} L",
        f"Pemakaian kumulatif {month_name} {d.year}: {f2(monthly_cum_l)} L",
        f"Total pemakaian tahun {d.year}: {f2(yearly_cum_l)} L",
        SEP,
        "Penerimaan HSD:",
        f"Penerimaan hari ini: {f2(receipt_today_l)} L",
        f"Penerimaan kumulatif {month_name} {d.year}: {f2(receipt_monthly_l)} L",
        SEP,
        f"Persediaan HSD - data pengukuran tangki {tanks['date_label']}:",
        f"Storage Tank - volume fisik: {f2(st['fisik'])} L",
        f"Storage Tank - dead stock: {f2(st['dead'])} L",
        f"Storage Tank - volume efektif: {f2(st['efektif'])} L",
        f"Storage Tank - ullage safety: {f2(st['ullage'])} L",
        f"Receiving Tank - volume fisik: {f2(rc['fisik'])} L",
        f"Receiving Tank - dead stock: {f2(rc['dead'])} L",
        f"Receiving Tank - volume efektif: {f2(rc['efektif'])} L",
        f"Receiving Tank - ullage safety: {f2(rc['ullage'])} L",
        f"Auxiliary Boiler Tank - volume fisik: {f2(ab['fisik'])} L",
        f"Auxiliary Boiler Tank - dead stock: {f2(ab['dead'])} L",
        f"Auxiliary Boiler Tank - volume efektif: {f2(ab['efektif'])} L",
        f"Auxiliary Boiler Tank - ullage tanpa safety: {f2(ab['ullage'])} L",
        SEP,
        f"Total volume efektif per tanggal laporan: {f2(eff)} L",
        f"Mampu operasi: {hop:.2f} Hari",
        f"Asumsi pemakaian: {f2(assumed_daily_l)} L/hari (Auxiliary Boiler, Diesel Fire Fighting, EDG)",
        SEP,
        "Terima kasih.",
        "KEPMO UBP Cilegon",
    ]
    return "\n".join(lines), {"effective_volume_l": str(eff), "hop_days": f"{hop:.2f}"}
