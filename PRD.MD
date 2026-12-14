# GASBOT — Product Requirements Document

Status: hampir final (pembaruan 2 Des 2026). Seluruh aturan perhitungan, format nominasi P3BS, saldo awal stok, dan jadwal pengiriman sudah dikonfirmasi operator. WAHA dan PostgreSQL tersedia menurut pengguna; konektivitas serta ID grup WA belum dikonfirmasi.

## Tujuan dan pengguna
Supplier PGN, PHE, dan bot nominasi P3BS tetap melapor lewat WhatsApp. Operator KEPMO tidak perlu menyalin ulang pesan ke Excel. Bot menyusun rekap gas UBP Cilegon (pembulatan 3 desimal) dan workbook monitoring/dashboard, lalu mengirimnya otomatis ke grup WA pukul **04.00 WIB** untuk data **H-1** begitu data lengkap.

## Ruang lingkup MVP dan kriteria penerimaan

| ID | Kebutuhan | Bukti penerimaan | Status implementasi |
|---|---|---|---|
| R1 | Terima webhook WAHA (`message` dan `message.edited`) dari grup yang diizinkan (PGN, PHE, P3BS); simpan ID, waktu terima, sumber, dan pesan asli. | Event berulang tidak menggandakan laporan; pesan bot sendiri diabaikan; pesan edit memicu versi baru. | Dedup, abaikan `fromMe`, tangani `message.edited`, dan filter `GASBOT_ALLOWED_CHATS` ada; ID grup belum diisi. |
| R2 | Ekstrak metrik PGN, PHE, dan nominasi P3BS (khusus baris `CL`); bedakan tanggal laporan dari waktu terima. | Hasil cocok dengan 9 pesan asli 28–30 Nov 2026 (PGN, PHE, P3BS). | Parser PGN, PHE, dan P3BS lolos 9 pesan asli dan dipanggil otomatis dari webhook. |
| R3 | Validasi angka dan satuan; nilai ambigu ditahan (`perlu_cek`), bukan dianggap nol. Revisi menggantikan versi aktif tanpa menghapus riwayat. **Tidak ada reply otomatis di grup supplier**; notifikasi cukup ke operator. | Pesan PGN 28 Nov (`760,539263000`) ditahan dan ditandai `perlu_cek`. | Penolakan format (`perlu_cek`) dan penyimpanan versi aktif/riwayat (`gasbot_reports`) ada; notifikasi operator belum. |
| R4 | Isi salinan workbook `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`: baris per tanggal di `INPUT PGN`, `INPUT PHE`, dan `STOCK HARIAN` / `KONTROL STOCK` sehingga `MONITORING HARIAN` dan `DASHBOARD` terbarui. | Template asli tidak berubah; nilai sesuai pesan dan saldo stok terbarui. | Struktur 7 sheet dipetakan; penulis workbook belum (`openpyxl` belum terpasang). |
| R5 | Susun rekap gas UBP Cilegon (format teks WA) dan ringkasan dashboard sesuai aturan operator. | Rekap 28–30 Nov 2026 dan rumus stok pola Priok terverifikasi pada 3 desimal (`ROUND_HALF_UP`). | `recap.py`, `POST /recap/preview`, dan halaman `/preview` selesai (termasuk rumus stok & P3BS). |
| R6 | Pukul **04.00 WIB** kirim rekap data **H-1** otomatis (tanpa persetujuan manual) ke grup WA bila data lengkap; bila belum lengkap, **tunda hingga lengkap**. Catat tujuan, versi, waktu, hasil di `gasbot_dispatch_log`. | Uji ke grup percobaan berhasil; kegagalan tercatat; tidak ada kirim ganda. | Tabel `gasbot_dispatch_log` ada; penjadwal 04.00 & klien kirim WAHA belum. |

**Di luar MVP:** blok UBP Priok (hanya dipakai sebagai referensi rumus stok). **Fase 2 (HSD — selesai di kode):** membaca pesan singkat dari grup `KEPMO-NIAGA` (`DD/MM/YYYY`, `REGU`, `Aux.Boiler`, `Diesel F.fighting`, `EDG`), menghitung kumulatif bulanan/tahunan (`YTD base 2026 = 18.054 L`), volume efektif (`saldo 30 Nov = 1.110.236,08 L`), dan HOP (`÷ 13.296 L/hari`), lalu **langsung mengirim otomatis** teks `Sheet1!A44` ke grup `Monitoring BBM Pembangkit` begitu pesan valid masuk (`GASBOT_HSD_AUTO_DISPATCH=true`, default aktif). Tombol manual `Cek & Kirim HSD` tetap tersedia di dashboard untuk uji ulang/koreksi.

## Aturan rekap (final — dikonfirmasi operator 1–2 Des 2026)

| Baris / aturan | Sumber / rumus | Catatan & verifikasi |
|---|---|---|
| Tanggal & hari | Tanggal laporan PGN (`Tgl dd/mm/yyyy`), Bahasa Indonesia, hari Minggu ditulis **`Minggu`** | Dikonfirmasi 2 Des 2026 |
| Pembulatan | **Dibulatkan** 3 angka di belakang koma (`ROUND_HALF_UP`) | Dikonfirmasi 2 Des 2026 |
| Nominasi CL | Pesan P3BS (`Nominasi PGN` / `Re-Nominasi PGN` / `ReNominasi PGN`), ambil baris **`CL : GSA + swap + stok`**; renominasi terbaru berlaku | Lolos 3 contoh 28–30 Nov ✔ |
| Validasi Max PGN | "Max" pada pesan PGN harus sama dengan total nominasi CL (`GSA + Swap + Stok`) | 25 / 29 / 29 ✔ |
| Pembagian realisasi | Real PGN (`bbtu/d`) dibagi berurutan **GSA → Swap → Stok** | 24 Nov: 34,106 → Swap 32 + Stok 2,106 ✔ |
| TOP GSA & TOP kum GSA | Selalu **`0`** | Dikonfirmasi 2 Des 2026 |
| Rumus stok harian (pola Priok) | Saldo awal per **30 Nov 2026** = **`27.077,322433 MMBTU`** (`27,077322 BBTU`, Excel atribusi `IP CL!U339`). Harian: bila `Real > (GSA + Swap)` → stok berkurang sebesar `Real Stok Terpakai`; bila `Real <= (GSA + Swap)` → sisa nominasi Swap menambah stok (`Nom Swap - Real Swap`). Operator bisa **override** saldo akhir aktual | Teruji identik dengan 3 contoh Priok 28–30 Nov ✔ |
| Real kum Swap | Akumulasi Bulanan Energy PGN ÷ 1000 | ✔ (peringatan bila GSA/Stok > 0) |
| Nom kum Swap | Jumlah nominasi harian Swap sejak tanggal 1 (mulai 1 Des dihitung dari 0) | ✔ |
| PHE OSES | Daily, Flow, Total, Rerata Bulanan (3 desimal), Linepack apa adanya | ✔ 3 hari |
| Revisi supplier | Pesan edit WhatsApp (`message.edited`) atau pesan baru (`Rev1.`) → buat versi baru; kumulatif dihitung ulang | Didukung di `main.py` & `store.py` |
| Jadwal & keterlambatan | Pesan masuk sebelum **01.00 WIB**; kirim otomatis pukul **04.00 WIB** untuk data **H-1**. Bila belum lengkap, tunggu hingga lengkap lalu kirim. Tanpa reply otomatis ke grup supplier | Dikonfirmasi 2 Des 2026 |

## Workbook baru (`Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`)
Operator menyiapkan workbook baru 7 sheet sebagai keluaran dashboard:
- `PETUNJUK`: panduan input khusus unit CL dan aturan override saldo stok.
- `INPUT PGN` (baris mulai 5, kol A–R): data harian PGN + nominasi/realisasi CL.
- `INPUT PHE` (baris mulai 5, kol A–I): data harian Gas Sales Report PHE OSES.
- `MONITORING HARIAN`: penggabungan harian PGN + PHE.
- `KONTROL STOCK`: saldo existing `27077.32243332704 MMBTU` per 30 Nov 2026 (`B5`) dan sel override manual (`C5`).
- `STOCK HARIAN`: mutasi harian saldo stok (`I5:I370`) dengan dukungan override operator.
- `DASHBOARD`: ringkasan tanggal terbaru (`MAX` dari `INPUT PGN` & `INPUT PHE`) beserta kartu total energi/volume/kumulatif/saldo stok dan rincian PGN + PHE.

## Pemetaan grup WhatsApp (input & output)
WAHA mengidentifikasi grup lewat JID (`...@g.us`), bukan nama grup; JID diisikan ke konfigurasi environment setelah grup uji dibuat dan akun WAHA bergabung.

| Peran | Grup uji (pilot) | Grup produksi |
|---|---|---|
| Input PHE | `TEST INPUT - Laporan PHE` | `Koordinasi Gas PHE OSES - PLTGU Cilegon` |
| Input PGN | `TEST INPUT - Laporan PGN` | `🇮🇩Koordinasi PGN-IP CLG🇮🇩` |
| Input Nominasi (P3BS) | `TEST INPUT - Nominasi gas` | `P2B-P3BS-PLNB-PGN Koordinasi` |
| Input HSD (fase 2) | `TEST INPUT - Laporan HSD` | `KEPMO-NIAGA` |
| Output Gas #1 | `TEST OUTPUT - Laporan Gas` | `Monitoring Gas Pembangkit` |
| Output Gas #2 | `TEST OUTPUT - laporan gas` | `OPERASI PLTGU CILEGON PGU` |
| Output HSD (fase 2) | `TEST OUTPUT - Laporan HSD` | `Monitoring BBM Pembangkit` |

## Pertanyaan tersisa sebelum live
1. **Tujuan notifikasi operator**: nomor/grup WA mana yang diisi di `GASBOT_OPERATOR_CHAT` bila ada pesan `perlu_cek`?
2. **Format kirim terkonfirmasi (2 Des 2026)**:
   - `GASBOT_OUTPUT_GAS_CHATS` (`Monitoring Gas Pembangkit`): **teks rekap WA saja**.
   - `GASBOT_OUTPUT_GAS_XLSX_CHATS` (`OPERASI PLTGU CILEGON PGU`): **teks rekap WA + file `.xlsx`** (`Workbook_IPCL_Gabungan_PGN_PHE_Dashboard`).

## Rancangan & lingkungan deploy
- **Host aplikasi**: server Ubuntu Docker (`/home/clgadmin01/apps/bot-kepmo-pltgucilegon`), berjalan di port **`3117`** via Docker Compose (`TZ=Asia/Jakarta`).
- **Database**: PostgreSQL di `10.8.140.69:5432`, database baru `gasbot` (kredensial disimpan di `.env`, tidak masuk repositori).
- **WAHA**: `http://10.8.140.67:3010`, session baru **`bot-kepmo`** (API key di `.env`).
- **Layanan**: Python/FastAPI untuk webhook, parser (PGN/PHE/P3BS), validasi, rekap, pembaruan workbook, dan pengiriman. Penjadwal harian 04.00 WIB (`Asia/Jakarta`).

## Batas peluncuran
- Pilot: kirim ke grup uji hingga 3 hari berturut-turut sesuai dengan pemeriksaan operator sebelum diarahkan ke grup produksi.
- Kredensial di luar repositori; batasi akses pesan mentah dan workbook; sepakati masa retensi.
