# GASBOT — Tracker MVP

Pembaruan: 2 Desember 2026. Aturan stok (pola Priok), pembulatan 3 desimal, hari `Minggu`, TOP GSA = 0, saldo awal `27077,3224 MMBTU` (30 Nov), parser nominasi P3BS, dan workbook dashboard baru sudah masuk. Unit test lulus **19/19**; uji PostgreSQL/WAHA nyata dan ID grup masih menunggu. **Siap** berarti bisa dimulai; **Menunggu** berarti ada dependensi.

| ID | Pekerjaan | Status | Dependensi / hasil yang menandai selesai |
|---|---|---|---|
| T0 | Catat kebutuhan dan batas MVP | Selesai | Seluruh aturan rekap & stok dikonfirmasi operator; HSD = fase 2; UBP Priok hanya referensi rumus stok. |
| T1 | Rancang model data | Selesai (skema) | `schema.sql` memuat `gasbot_messages`, `gasbot_reports` (PGN/PHE/P3BS berversi), `gasbot_stock_ledger` (seed 30 Nov `27.077322 BBTU` + override), dan `gasbot_dispatch_log`. Belum diuji di PostgreSQL nyata. |
| T2 | Skenario uji | Berjalan | 19 unit test mencakup 9 pesan asli (PGN/PHE/P3BS), 3 rekap manual, 3 contoh stok Priok, `Rev1.`, angka salah format, revisi versi, duplikat, filter grup, dan pratinjau rekap. Belum: uji PostgreSQL nyata, penjadwal 04.00, gagal kirim. |
| T3 | Konfirmasi input operasional | Selesai (uji) | JID 4 grup `TEST INPUT` & 3 grup `TEST OUTPUT` sudah terverifikasi lewat `/waha/groups`. Format Output Gas: teks saja (`GASBOT_OUTPUT_GAS_CHATS`) dan teks + `.xlsx` (`GASBOT_OUTPUT_GAS_XLSX_CHATS`). |
| T4 | Uji integrasi WAHA dan PostgreSQL | Berjalan | Docker port `3117` + WAHA session `bot-kepmo` sudah jalan & `/waha/groups` berhasil mengambil seluruh JID grup uji. Tinggal uji webhook pesan asli & pengiriman ke grup `TEST OUTPUT`. |
| T5 | Parser, validasi, koreksi | Selesai (kode) | Parser PGN, PHE, P3BS + penyimpanan versi + notifikasi `perlu_cek` ke `GASBOT_OPERATOR_CHAT` (tanpa reply ke grup supplier). |
| T6 | Generator rekap & workbook dashboard | Selesai (kode) | `recap.py`, `workbook_writer.py` (isi salinan `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`), `POST /recap/preview`, `GET /preview`, dan monitoring `GET /dashboard`. |
| T7 | Penjadwal 04.00 dan pengiriman | Selesai (kode) | `dispatcher.py` + `waha.send_text`/`send_file` + `POST /recap/dispatch` + tombol `Kirim Uji Rekap` di `/dashboard` + penjadwal 04.00 WIB (`GASBOT_SCHEDULER_ENABLED=true`) dengan idempotensi di `gasbot_dispatch_log`. Siap diuji di grup `TEST OUTPUT`. |
| T8 | Persetujuan operasional | Menunggu T7 | Pilot 3 hari berturut-turut di grup uji cocok sebelum kirim ke grup produksi. |
| T9 | Laporan HSD (fase 2) | Selesai (kode) | Parser pesan KEPMO-NIAGA (`DD/MM/YYYY`, `REGU`, `Aux.Boiler`, `Diesel F.fighting`, `EDG`), `gasbot_hsd_ledger` (seed 30 Nov `1,110,236.08 L`, YTD base `18,054 L`), `hsd_recap.py` (sesuai `Sheet1!A44` Excel HSD), `POST /hsd/dispatch`, kartu HSD + tombol `Cek & Kirim HSD` (pratinjau sebelum kirim) di `/dashboard`. Siap diuji di grup `TEST INPUT/OUTPUT - Laporan HSD`. |

## Bukti uji terakhir (14 Des 2026)
- `python -m unittest -v test_gas_parser test_samples test_app` → **27 OK** (mencakup parser & dispatcher Gas + HSD).
- `fixtures/` berisi 9 pesan asli (PGN, PHE, P3BS) dan 3 rekap manual 28–30 Nov 2026.
- Rumus stok `next_stock_available` cocok persis dengan 3 contoh UBP Priok (39.838 → 42.041 → 37.779 BBTU).
- `schema.sql` dan `smoke.ps1` belum dijalankan terhadap PostgreSQL di mesin ini.

## Langkah berikutnya
1. Konfirmasi 2 hal ke user/operator: **ID grup WA** (sumber, tujuan, uji) dan **format kirim `DASHBOARD`** (gambar/PDF/Excel + teks rekap WA?).
2. Implementasikan penulis workbook `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx` (T6) dan perbarui halaman `/preview` agar juga menerima input P3BS & stok kemarin.
3. Uji `schema.sql`, `smoke.ps1`, dan koneksi WAHA di lingkungan uji (T4), lalu bangun penjadwal 04.00 WIB + pengirim WAHA (T7).
