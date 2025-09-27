
from routes import init_db
# run.py
from app import app, socketio, db

def init_db():
    with app.app_context():
        db.create_all()
        print("Database tables created successfully!")

if __name__ == '__main__':
    init_db()
    print("Starting Flask application with SocketIO...")
    socketio.run(app, host='0.0.0.0', port=5002, debug=True)