"""
Small helper to add the `media_url` column to the `messages` table in a local
SQLite database when migrations haven't been applied yet.

Usage:
  python add_media_column.py

The script will try to discover the DB file from common locations and from
`config.Config.SQLALCHEMY_DATABASE_URI`. It will only ALTER the table if the
column is missing.
"""
import os
import sqlite3
import sys
from urllib.parse import urlparse

try:
    # Try to import the app config to discover the configured DB URI
    from config import Config
    configured_uri = getattr(Config, 'SQLALCHEMY_DATABASE_URI', None)
except Exception:
    configured_uri = None

ROOT = os.path.dirname(os.path.abspath(__file__))


def uri_to_path(uri: str):
    if not uri:
        return None
    # Only handle sqlite URIs here
    if uri.startswith('sqlite:///'):
        path = uri.replace('sqlite:///', '')
        # If relative path, make it relative to repo root
        if not os.path.isabs(path):
            path = os.path.join(ROOT, path)
        return os.path.normpath(path)
    if uri.startswith('sqlite://'):
        # sqlite://:memory: or other forms
        return None
    return None


def find_db_files():
    candidates = []
    # From configured URI
    p = uri_to_path(configured_uri) if configured_uri else None
    if p:
        candidates.append(p)

    # Common repo instance files
    candidates += [
        os.path.join(ROOT, 'instance', 'connectify.db'),
        os.path.join(ROOT, 'instance', 'database.db'),
        os.path.join(ROOT, 'connectify.db'),
        os.path.join(ROOT, 'database.db')
    ]

    # Remove duplicates while preserving order
    seen = set()
    out = []
    for c in candidates:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def ensure_media_column(db_path: str):
    if not os.path.exists(db_path):
        print(f"DB not found: {db_path}")
        return False

    print(f"Checking DB: {db_path}")
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info('messages')")
        cols = [r[1] for r in cur.fetchall()]
        if 'media_url' in cols:
            print("media_url column already exists.")
            conn.close()
            return True

        print("media_url not found — adding column...")
        try:
            cur.execute("ALTER TABLE messages ADD COLUMN media_url VARCHAR(300)")
            conn.commit()
            print("media_url column added successfully.")
            conn.close()
            return True
        except Exception as e:
            print(f"Failed to add column: {e}")
            conn.close()
            return False

    except Exception as e:
        print(f"Error inspecting DB {db_path}: {e}")
        return False


def main():
    dbs = find_db_files()
    if not dbs:
        print("No DB candidates found.")
        sys.exit(1)

    for db in dbs:
        ok = ensure_media_column(db)
        if ok:
            print(f"Done for {db}")
            return

    print("No DB was updated. If your app uses a different DATABASE_URL, set it in the environment or run alembic.")
    sys.exit(2)


if __name__ == '__main__':
    main()
