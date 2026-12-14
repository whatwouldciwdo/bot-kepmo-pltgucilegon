# GASBOT: inbox lokal

Prasyarat: Python 3.10+, PostgreSQL lokal dengan database uji `gasbot` yang sudah dibuat, serta `psql` di PATH. Jalankan dari root proyek (PowerShell):

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL = Read-Host 'URI database uji (postgresql://user:password@localhost:5432/gasbot)'
$env:GASBOT_KEY = [guid]::NewGuid().ToString('N')
psql $env:DATABASE_URL -v ON_ERROR_STOP=1 -f schema.sql
.\.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Untuk smoke test, hentikan server dengan Ctrl+C, lalu jalankan di sesi yang sama agar environment tetap tersedia:

```powershell
$server = Start-Process .\.venv\Scripts\python -ArgumentList '-m uvicorn main:app --host 127.0.0.1 --port 8000' -PassThru
# Tunggu sampai server siap, lalu:
try { .\smoke.ps1 } finally { Stop-Process -Id $server.Id }
```

Uji menambah satu pesan sintetis per eksekusi. Jangan arahkan ke database produksi.

## Endpoint
Semua endpoint API memakai header `X-API-Key`. Setel `GASBOT_ALLOWED_CHATS` (ID grup WAHA dipisah koma) bila ingin membatasi pengirim webhook.

- `POST /webhooks/waha` — simpan event `message` dan `message.edited` WAHA sekali per `(session, message_id)`, lalu otomatis parse PGN, PHE, atau nominasi P3BS dan simpan versi laporan di `gasbot_reports` (`diproses`, `sama_dengan_aktif`, `bukan_laporan`, atau `perlu_cek`). Event `fromMe` diabaikan.
- `GET /messages?limit=50` — daftar pesan terbaru (maks. 100) beserta status pemrosesan.
- `GET /reports?report_date=YYYY-MM-DD` — daftar semua versi laporan/nominasi pada tanggal tersebut (versi aktif lebih dulu).
- `POST /reports/preview` dengan body `{"body": "<teks laporan>"}` — parse satu laporan PGN, PHE, atau nominasi P3BS; tidak menyimpan apa pun.
- `POST /recap/preview` — susun pratinjau teks rekap dari teks pesan (`pgn_body` + `phe_body`, opsional `p3bs_body` / `prev_stock_available`) atau dari versi aktif di database (`report_date`); tidak mengirim apa pun.
- `POST /recap/dispatch` — susun rekap + workbook `.xlsx` untuk satu tanggal lalu kirim ke `GASBOT_OUTPUT_GAS_CHATS` (teks saja) dan `GASBOT_OUTPUT_GAS_XLSX_CHATS` (teks + `.xlsx`), dengan log & pencegahan kirim ganda di `gasbot_dispatch_log`. Mendukung `dry_run: true`.
- `POST /hsd/dispatch` — susun laporan WhatsApp HSD (format `Sheet1!A44`) dari pesan `KEPMO-NIAGA` lalu kirim ke `GASBOT_OUTPUT_HSD_CHATS` (mendukung `dry_run: true` untuk pratinjau konfirmasi operator).
- `GET /` atau `GET /dashboard` — halaman monitoring alur data harian (Webhook → PGN → PHE → P3BS → Stok & Kirim), status koneksi PostgreSQL/WAHA, dan daftar pesan error (`perlu_cek`).
- `GET /dashboard/status?report_date=YYYY-MM-DD` — API JSON untuk halaman monitoring (default tanggal H-1).
- `GET /preview` — halaman HTML sederhana untuk mencoba pratinjau rekap dari browser (meminta `X-API-Key` di form).
- `GET /waha/groups` — daftar grup WhatsApp beserta JID (`...@g.us`) dari session WAHA aktif (untuk menyalin ID grup uji/produksi).
- `GET /health` — pemeriksaan kesehatan kontainer Docker (tanpa autentikasi).

## Deploy Docker (Ubuntu, port 3117)
Di server Ubuntu (`/home/clgadmin01/apps`):

```bash
git clone https://github.com/whatwouldciwdo/bot-kepmo-pltgucilegon.git
cd bot-kepmo-pltgucilegon
cp .env.example .env
# Edit .env: isi DATABASE_URL, GASBOT_KEY, WHATSAPP_API_KEY, GASBOT_WEBHOOK_URL
docker compose up -d --build
# Buat database gasbot, terapkan schema.sql, dan buat/jalankan session WAHA "bot-kepmo":
docker compose exec gasbot python setup_deploy.py
```

Setelah session `bot-kepmo` aktif dan QR WhatsApp dipindai di dashboard WAHA (`http://10.8.140.67:3010`), ambil daftar JID grup uji:

```bash
curl -H "X-API-Key: <GASBOT_KEY>" http://127.0.0.1:3117/waha/groups
```

Unit test (tidak butuh database). `test_samples` memakai 9 pesan asli (PGN, PHE, P3BS) dan 3 rekap manual 28–30 Nov 2026 di `fixtures/`:

```powershell
.\.venv\Scripts\python -m unittest -v test_gas_parser test_samples test_app
```

## Batasan saat ini
Belum ada penulis salinan workbook `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`, penjadwal 04.00 WIB, notifikasi operator saat `perlu_cek`, atau pengiriman WhatsApp ke WAHA. Lihat [TRACKER.MD](TRACKER.MD) dan [PRD.MD](PRD.MD). Sebelum membuka akses jaringan, konfirmasikan format event WAHA, autentikasi webhook yang didukung, pemisahan akses operator, dan daftar sumber yang diizinkan.