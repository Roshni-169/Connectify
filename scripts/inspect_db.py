from config import Config
import sqlite3
import os


def get_sqlite_path(uri):
    if uri.startswith('sqlite:///'):
        return uri.replace('sqlite:///', '')
    if uri.startswith('sqlite://'):
        return uri.replace('sqlite://', '')
    raise ValueError('Unsupported DB URI for this helper: ' + uri)


def main():
    uri = Config.SQLALCHEMY_DATABASE_URI
    try:
        db_path = get_sqlite_path(uri)
    except Exception as e:
        print('Error parsing DB URI:', e)
        return

    print('Using DB path:', db_path)
    print('Exists:', os.path.exists(db_path))

    if not os.path.exists(db_path):
        print("Database file not found. Start the app or create the DB first.")
        return

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        cur.execute("PRAGMA table_info(posts);")
        rows = cur.fetchall()
        if not rows:
            print("No table 'posts' found or table has no columns.")
        else:
            print('posts table columns:')
            for r in rows:
                # PRAGMA table_info: cid, name, type, notnull, dflt_value, pk
                print(f" - {r[1]} ({r[2]}) default={r[4]}")
    finally:
        conn.close()

if __name__ == '__main__':
    main()
