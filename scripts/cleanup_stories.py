"""Small maintenance script to remove expired stories from DB and delete files.

Usage (PowerShell):
    py .\scripts\cleanup_stories.py

This script loads the app, finds expired stories (expires_at <= now), deletes DB rows
and removes the stored media file from `static/uploads/stories/` when present.
"""
import os
from datetime import datetime

from app import create_app
from extensions import db
from models import Story


def main():
    app = create_app()
    with app.app_context():
        now = datetime.utcnow()
        expired = Story.query.filter(Story.expires_at <= now).all()
        if not expired:
            print('No expired stories found.')
            return

        print(f'Found {len(expired)} expired stories. Deleting...')
        removed = 0
        for s in expired:
            try:
                # delete file if exists
                path = os.path.join(app.root_path, 'static', 'uploads', 'stories', s.media_filename)
                if os.path.exists(path):
                    try:
                        os.remove(path)
                        print(f'Removed file: {path}')
                    except Exception as e:
                        print(f'Failed to remove file {path}: {e}')

                db.session.delete(s)
                removed += 1
            except Exception as e:
                print(f'Error deleting story {s.id}: {e}')

        try:
            db.session.commit()
            print(f'Deleted {removed} expired stories from DB.')
        except Exception as e:
            db.session.rollback()
            print('Failed to commit DB changes:', e)


if __name__ == '__main__':
    main()
