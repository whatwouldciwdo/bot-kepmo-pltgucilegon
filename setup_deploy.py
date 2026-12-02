"""Inisialisasi database PostgreSQL (buat DB + jalankan schema.sql) dan session WAHA.

Jalankan sekali saat deploy:
    docker compose exec gasbot python setup_deploy.py
"""
import os
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg
from psycopg import sql

import waha


def ensure_database(db_url):
    parsed = urlparse(db_url)
    dbname = parsed.path.lstrip("/")
    if not dbname:
        raise ValueError("DATABASE_URL harus menyertakan nama database (mis. /gasbot)")
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=10) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
            print(f"Database '{dbname}' berhasil dibuat.")
        else:
            print(f"Database '{dbname}' sudah ada.")
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(db_url, connect_timeout=10) as conn:
        conn.execute(schema)
        conn.commit()
    print("schema.sql berhasil diterapkan.")


def main():
    db_url = os.environ.get("DATABASE_URL", "")
    if db_url:
        ensure_database(db_url)
    else:
        print("Lewati DB: DATABASE_URL belum disetel.")

    if os.environ.get("WHATSAPP_API_URL"):
        webhook_url = os.environ.get("GASBOT_WEBHOOK_URL") or None
        gasbot_key = os.environ.get("GASBOT_KEY") or None
        res = waha.ensure_session(webhook_url=webhook_url, webhook_api_key=gasbot_key)
        print("Session WAHA siap:", res.get("name"), res.get("status"))
    else:
        print("Lewati WAHA: WHATSAPP_API_URL belum disetel.")


if __name__ == "__main__":
    main()
