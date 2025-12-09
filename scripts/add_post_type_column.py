from config import Config
import sqlite3
import sys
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
        sys.exit(1)

    if not os.path.exists(db_path):
        print(f"Database file not found at '{db_path}'. Make sure the app has created the DB.")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    try:
        cur.execute("PRAGMA table_info(posts);")
        cols = [row[1] for row in cur.fetchall()]
    except Exception as e:
        print('Error reading table info for posts:', e)
        conn.close()
        sys.exit(1)

    if 'post_type' in cols:
        print("Column 'post_type' already exists on 'posts'. Nothing to do.")
        conn.close()
        return

    try:
        cur.execute("ALTER TABLE posts ADD COLUMN post_type VARCHAR(20) DEFAULT 'post';")
        conn.commit()
        print("Successfully added 'post_type' column to 'posts'.")
    except Exception as e:
        print('Error altering table:', e)
        conn.rollback()
        sys.exit(1)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
