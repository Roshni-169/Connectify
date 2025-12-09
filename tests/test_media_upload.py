import io
import os
from app import create_app
from extensions import db
from models import User


def test_upload_media_endpoint(tmp_path):
    app = create_app()
    app.config['TESTING'] = True
    # Use a temporary sqlite database for tests
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'

    with app.app_context():
        db.drop_all()
        db.create_all()
        # create a user
        u = User(username='tester', email='tester@example.com')
        u.set_password('password')
        db.session.add(u)
        db.session.commit()

        client = app.test_client()
        # set session user_id
        with client.session_transaction() as sess:
            sess['user_id'] = u.id

        # prepare a tiny PNG-ish byte stream (not a real full image but sufficient for endpoint)
        data = {
            'media': (io.BytesIO(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'), 'test.png')
        }
        resp = client.post('/api/messages/upload_media', data=data, content_type='multipart/form-data')
        assert resp.status_code == 200
        j = resp.get_json()
        assert j.get('success') is True
        assert 'media_url' in j
        assert j.get('type') in ('image', 'video')
