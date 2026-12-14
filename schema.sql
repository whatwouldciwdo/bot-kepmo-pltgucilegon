CREATE TABLE IF NOT EXISTS gasbot_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session text NOT NULL,
    message_id text NOT NULL,
    sender text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'belum_diproses',
    raw_event jsonb NOT NULL,
    UNIQUE (session, message_id)
);

-- Laporan & nominasi berversi (PGN, PHE, P3BS, HSD). Satu versi aktif per (supplier, tanggal laporan);
-- versi lama tetap disimpan sebagai riwayat (R3).
CREATE TABLE IF NOT EXISTS gasbot_reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier text NOT NULL CHECK (supplier IN ('PGN', 'PHE', 'P3BS', 'HSD')),
    report_date date NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    metrics jsonb NOT NULL,
    nomination_revision integer,
    source_message_id bigint NOT NULL REFERENCES gasbot_messages (id),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (supplier, report_date, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS gasbot_reports_one_active
    ON gasbot_reports (supplier, report_date) WHERE is_active;

-- Perbarui constraint CHECK bila tabel sudah dibuat sebelumnya.
ALTER TABLE gasbot_reports DROP CONSTRAINT IF EXISTS gasbot_reports_supplier_check;
ALTER TABLE gasbot_reports ADD CONSTRAINT gasbot_reports_supplier_check
    CHECK (supplier IN ('PGN', 'PHE', 'P3BS', 'HSD'));

-- Status pesan: belum_diproses, diproses, sama_dengan_aktif, bukan_laporan, perlu_cek.
ALTER TABLE gasbot_messages ADD COLUMN IF NOT EXISTS processed_at timestamptz;
ALTER TABLE gasbot_messages ADD COLUMN IF NOT EXISTS parse_error text;
ALTER TABLE gasbot_messages ADD COLUMN IF NOT EXISTS report_id bigint REFERENCES gasbot_reports (id);

-- Saldo stok harian PLN EPI (dalam BBTU; 1 BBTU = 1000 MMBTU).
-- Operator dapat menimpa saldo akhir aktual dari Excel atribusi (is_override = true).
CREATE TABLE IF NOT EXISTS gasbot_stock_ledger (
    report_date date PRIMARY KEY,
    opening_bbtu numeric(18, 6),
    delta_bbtu numeric(18, 6),
    closing_bbtu numeric(18, 6) NOT NULL,
    is_override boolean NOT NULL DEFAULT false,
    note text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Saldo awal dari Excel existing IP CL!U339 per 30 Nov 2026 = 27077.32243332704 MMBTU.
INSERT INTO gasbot_stock_ledger (report_date, closing_bbtu, is_override, note)
VALUES ('2026-11-30', 27.077322, true, 'Saldo awal Excel atribusi IP CL!U339 (27077.3224 MMBTU)')
ON CONFLICT (report_date) DO NOTHING;

-- Log pengiriman rekap ke WhatsApp (R6).
CREATE TABLE IF NOT EXISTS gasbot_dispatch_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_date date NOT NULL,
    target_chat text NOT NULL,
    recap_version integer NOT NULL CHECK (recap_version > 0),
    status text NOT NULL CHECK (status IN ('terkirim', 'gagal', 'tertunda')),
    payload_text text,
    response_detail jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Buku besar stok efektif HSD (dalam Liter) — Fase 2.
CREATE TABLE IF NOT EXISTS gasbot_hsd_ledger (
    report_date date PRIMARY KEY,
    usage_l numeric(18, 2) NOT NULL DEFAULT 0,
    receipt_l numeric(18, 2) NOT NULL DEFAULT 0,
    effective_volume_l numeric(18, 2) NOT NULL,
    is_override boolean NOT NULL DEFAULT false,
    note text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Saldo efektif awal HSD per 30 Nov 2026 dari Laporan HSD dan WA HSD - Disederhanakan.xlsx (AG35).
INSERT INTO gasbot_hsd_ledger (report_date, usage_l, receipt_l, effective_volume_l, is_override, note)
VALUES ('2026-11-30', 0, 0, 1110236.08, true, 'Saldo efektif 30 Nov 2026 (Excel HSD AG35)')
ON CONFLICT (report_date) DO NOTHING;
