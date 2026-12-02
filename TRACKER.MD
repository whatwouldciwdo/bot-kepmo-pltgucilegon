# GASBOT — Tracker MVP

Pembaruan: 2 Desember 2026. Aturan stok (pola Priok), pembulatan 3 desimal, hari `Minggu`, TOP GSA = 0, saldo awal `27077,3224 MMBTU` (30 Nov), parser nominasi P3BS, dan workbook dashboard baru sudah masuk. Unit test lulus **19/19**; uji PostgreSQL/WAHA nyata dan ID grup masih menunggu. **Siap** berarti bisa dimulai; **Menunggu** berarti ada dependensi.

| ID | Pekerjaan | Status | Dependensi / hasil yang menandai selesai |
|---|---|---|---|
| T0 | Catat kebutuhan dan batas MVP | Selesai | Seluruh aturan rekap & stok dikonfirmasi operator; HSD = fase 2; UBP Priok hanya referensi rumus stok. |
| T1 | Rancang model data | Selesai (skema) | `schema.sql` memuat `gasbot_messages`, `gasbot_reports` (PGN/PHE/P3BS berversi), `gasbot_stock_ledger` (seed 30 Nov `27.077322 BBTU` + override), dan `gasbot_dispatch_log`. Belum diuji di PostgreSQL nyata. |
| T2 | Skenario uji | Berjalan | 19 unit test mencakup 9 pesan asli (PGN/PHE/P3BS), 3 rekap manual, 3 contoh stok Priok, `Rev1.`, angka salah format, revisi versi, duplikat, filter grup, dan pratinjau rekap. Belum: uji PostgreSQL nyata, penjadwal 04.00, gagal kirim. |
| T3 | Konfirmasi input operasional | Hampir selesai | Aturan bisnis & pemetaan 4 grup input + 3 grup output (uji & produksi) sudah masuk PRD. Tinggal: (1) JID grup uji (`...@g.us`), (2) format kirim ke 2 grup Output Gas (teks / `.xlsx` / gambar `DASHBOARD`), (3) tujuan notifikasi operator untuk pesan `perlu_cek`. |
| T4 | Uji integrasi WAHA dan PostgreSQL | Siap (deploy Docker) | `Dockerfile`, `docker-compose.yml` (port `3117`), `.env.example`, `waha.py`, `setup_deploy.py`, `GET /health`, dan `GET /waha/groups` siap. Tinggal deploy di `/home/clgadmin01/apps`, jalankan `setup_deploy.py` untuk buat DB `gasbot` + session WAHA `bot-kepmo`, scan QR, lalu ambil JID grup uji. |
| T5 | Parser, validasi, koreksi | Berjalan | Selesai: parser PGN, PHE, dan P3BS (baris `CL` + nomor revisi), otomatis dipanggil dari webhook, tanpa reply otomatis ke grup supplier. Belum: notifikasi `perlu_cek` ke operator. |
| T6 | Generator rekap & workbook dashboard | Berjalan | Selesai: `recap.py` (pembulatan 3 desimal, `Minggu`, TOP GSA=0, `next_stock_available` pola Priok), `POST /recap/preview` (dukung `p3bs_body` & `prev_stock_available`), dan `GET /preview`. Belum: penulis workbook `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx` + render `DASHBOARD` (butuh `openpyxl` + LibreOffice/Excel). |
| T7 | Penjadwal 04.00 dan pengiriman | Menunggu T3 (ID grup & format dashboard), T4 | Kirim H-1 pukul 04.00 WIB bila lengkap, tunda sampai lengkap, tanpa persetujuan manual, catat ke `gasbot_dispatch_log` tanpa kirim ganda (R6). |
| T8 | Persetujuan operasional | Menunggu T7 | Pilot 3 hari berturut-turut di grup uji cocok sebelum kirim ke grup produksi. |
| T9 | Laporan HSD (fase 2) | Siap (contoh diterima) | 3 contoh pesan HSD 28–30 Nov dari KEPMO NIAGA sudah ada; dikerjakan setelah gas live. |

## Bukti uji terakhir (2 Des 2026)
- `python -m unittest -v test_gas_parser test_samples test_app` → **22 OK** (mencakup halaman & API monitoring `/dashboard`, `/dashboard/status`, `/waha/groups`, `/health`).
- `fixtures/` berisi 9 pesan asli (PGN, PHE, P3BS) dan 3 rekap manual 28–30 Nov 2026.
- Rumus stok `next_stock_available` cocok persis dengan 3 contoh UBP Priok (39.838 → 42.041 → 37.779 BBTU).
- `schema.sql` dan `smoke.ps1` belum dijalankan terhadap PostgreSQL di mesin ini.

## Langkah berikutnya
1. Konfirmasi 2 hal ke user/operator: **ID grup WA** (sumber, tujuan, uji) dan **format kirim `DASHBOARD`** (gambar/PDF/Excel + teks rekap WA?).
2. Implementasikan penulis workbook `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx` (T6) dan perbarui halaman `/preview` agar juga menerima input P3BS & stok kemarin.
3. Uji `schema.sql`, `smoke.ps1`, dan koneksi WAHA di lingkungan uji (T4), lalu bangun penjadwal 04.00 WIB + pengirim WAHA (T7).
