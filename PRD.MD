# GASBOT — Product Requirements Document

Status: hampir final (pembaruan 2 Des 2026). Seluruh aturan rekap, contoh pesan P3BS, saldo awal stok, contoh HSD, dan workbook dashboard baru (`Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`) sudah diterima. Hanya tinggal **nama/ID grup WA** (sumber, tujuan, uji) dan konfirmasi format kirim dashboard.

## Tujuan dan pengguna
Supplier PGN, PHE, dan bot nominasi P3BS tetap melapor lewat WhatsApp. Operator KEPMO tidak perlu menyalin ulang pesan ke Excel. Bot menyimpan data harian ke workbook dashboard dan mengirim rekap gas UBP Cilegon untuk data **H-1** ke grup WA pukul **04.00 WIB** secara otomatis begitu data lengkap.

## Ruang lingkup MVP dan kriteria penerimaan

| ID | Kebutuhan | Bukti penerimaan | Status implementasi |
|---|---|---|---|
| R1 | Terima webhook WAHA (`message` dan `message.edited`) dari grup yang diizinkan (PGN, PHE, P3BS); simpan ID, waktu terima, sumber, dan pesan asli. | Event berulang tidak menggandakan laporan; pesan bot sendiri diabaikan; pesan edit memicu versi baru. | Dedup, abaikan `fromMe`, tangani `message.edited`, dan filter `GASBOT_ALLOWED_CHATS` ada; ID grup belum diisi. |
| R2 | Ekstrak metrik PGN, PHE, dan nominasi P3BS (khusus baris `CL`); bedakan tanggal laporan dari waktu terima. | Hasil cocok dengan 9 pesan asli 28–30 Nov 2026 (3 PGN, 3 PHE, 3 P3BS). | Parser PGN, PHE, dan P3BS lolos seluruh fixture dan dipanggil otomatis dari webhook. |
| R3 | Validasi angka dan satuan; nilai ambigu ditahan (`perlu_cek`), bukan dianggap nol. **Tidak ada reply otomatis di grup supplier**; cukup beri tahu operator. Revisi (`RevN.` atau edit WA) menggantikan versi aktif tanpa menghapus riwayat. | Pesan 28 Nov (angka akumulasi salah format) ditahan dan ditandai. | Penolakan format (`perlu_cek`) dan versi aktif/riwayat (`gasbot_reports`) ada; notifikasi ke operator belum. |
| R4 | Isi salinan `Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx` pada `INPUT PGN`, `INPUT PHE`, dan `STOCK HARIAN` / `KONTROL STOCK` (menggantikan template lama `Laporan Gas KEPMO.xlsx`). | Template asli tidak berubah; `DASHBOARD` menampilkan tanggal terbaru beserta total energi/volume dan saldo stok yang benar. | Struktur 7 sheet dipetakan; penulis workbook & ekspor dashboard belum. |
| R5 | Susun rekap gas UBP Cilegon (pembulatan 3 desimal, hari `Minggu`, TOP GSA = 0, mutasi stok pola Priok). | Rekap 28–30 Nov dan perhitungan stok 3 contoh Priok cocok 100% di unit test. | `recap.py`, `POST /recap/preview`, dan halaman `/preview` tersedia; stok & P3BS terintegrasi. |
| R6 | Pukul 04.00 WIB kirim rekap H-1 ke grup WA tanpa persetujuan manual bila data lengkap; bila belum, tunda sampai lengkap. Catat tujuan, versi, waktu, hasil di `gasbot_dispatch_log`. | Uji ke grup percobaan berhasil; kegagalan tercatat; tidak ada kirim ganda. | Tabel `gasbot_dispatch_log` ada di `schema.sql`; penjadwal & pengirim WAHA belum. |

**Di luar MVP:** blok UBP Priok (hanya dipakai sebagai referensi rumus stok). **Fase 2:** laporan HSD otomatis dari grup KEPMO NIAGA (3 contoh pesan HSD 28–30 Nov sudah diterima; formatnya sudah siap pakai, tinggal parser & jadwal).

## Aturan rekap (dikonfirmasi operator 1–2 Des 2026)

| Baris / aturan | Sumber / rumus | Status verifikasi |
|---|---|---|
| Tanggal & jadwal | Data **H-1**, dikirim pukul **04.00 WIB** (pesan PGN, PHE, P3BS masuk sebelum 01.00). Nama hari Minggu = **`Minggu`**. | ✔ |
| Nominasi CL | Baris `CL : GSA <x> + swap <y> + stok <z>` dari grup P3BS (`Nominasi PGN` / `Re-Nominasi PGN` / `ReNominasi PGN`); revisi terbaru berlaku. | ✔ (3 contoh) |
| Pembulatan | **Dibulatkan** 3 angka di belakang koma (`ROUND_HALF_UP`). | ✔ |
| Pembagian realisasi PGN | Berurutan GSA → Swap → Stok. TOP PGN dan TOP kum GSA = **0**. | ✔ |
| Mutasi stok PLN EPI | Pola Priok: jika Real setelah GSA > Nom Swap → stok berkurang `Real - Swap`; jika Real ≤ Nom Swap → sisa nominasi Swap (`Swap - Real`) **menambah stok**. | ✔ (3 contoh Priok) |
| Saldo awal stok | Excel atribusi `IP CL!U339` per 30 Nov 2026 = **`27.077,322433 MMBTU`** (`27,077322 BBTU`). Operator dapat melakukan **override saldo akhir** sewaktu-waktu. | ✔ (seed di `schema.sql`) |
| Real kum Swap | Akumulasi Bulanan Energy PGN ÷ 1000 (dibulatkan 3 desimal). | ✔ |
| Nom kum Swap | Jumlah nominasi harian Swap sejak tanggal 1 bulan berjalan (perlu angka awal bila mulai di tengah bulan). | ✔ |
| PHE OSES | Daily, Flow, Total, Rerata Bulanan (3 desimal), Linepack apa adanya. | ✔ |
| Revisi & pesan salah | Revisi lewat pesan edit WA atau `RevN.`; kumulatif dihitung ulang. **Dilarang reply otomatis di grup supplier**. | ✔ |
| Data belum lengkap jam 04.00 | Rekap ditunda, langsung dikirim begitu lengkap tanpa menunggu persetujuan manual. | ✔ |

## Temuan workbook baru (`Workbook_IPCL_Gabungan_PGN_PHE_Dashboard (5).xlsx`)
Tujuh sheet: `PETUNJUK`, `INPUT PGN` (khusus unit CL), `INPUT PHE`, `MONITORING HARIAN`, `KONTROL STOCK` (saldo awal 27077,322433 MMBTU + kolom override operator), `DASHBOARD` (otomatis mengambil tanggal terbaru dari `INPUT PGN`/`INPUT PHE`), dan `STOCK HARIAN` (saldo bergulir harian + dukungan override).

## Yang masih perlu dikonfirmasi sebelum live
1. **Nama / ID grup WA**: grup sumber (PGN, PHE, P3BS), grup tujuan rekap produksi, dan grup uji untuk pilot.
2. **Format pengiriman dashboard ke grup WA**: apakah bot mengirim **teks rekap WA + gambar/PDF sheet DASHBOARD**, **file `.xlsx`**, atau **gambar DASHBOARD saja**?
3. **Nom Kum Swap awal** jika bot mulai berjalan di tengah bulan (jika mulai tanggal 1, mulai dari 0).
4. **Tujuan notifikasi operator** jika ada pesan `perlu_cek` atau data terlambat lewat jam 04.00.

## Rancangan
WAHA sebagai transport; layanan Python/FastAPI untuk webhook, parser (PGN/PHE/P3BS), validasi, rekap, pembaruan workbook, dan pengiriman; PostgreSQL untuk pesan (`gasbot_messages`), laporan & nominasi berversi (`gasbot_reports`), buku besar stok (`gasbot_stock_ledger`), dan log kirim (`gasbot_dispatch_log`). Penjadwal harian 04.00 WIB (`Asia/Jakarta`).
