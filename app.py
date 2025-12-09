# app.py
from flask import Flask, session, current_app
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timedelta
import atexit
import os
import click
from config import Config
from extensions import db, mail, cache, migrate, socketio, csrf
from datetime import datetime, timedelta
from flask_wtf.csrf import CSRFProtect
from flask_socketio import emit, join_room, leave_room
from itsdangerous import URLSafeTimedSerializer
from models import User, Message  # Make sure you have these models

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # Initialize extensions
    db.init_app(app)
    mail.init_app(app)
    cache.init_app(app)
    migrate.init_app(app, db)
    
    # Initialize CSRF protection
    csrf.init_app(app)
    
    # Register blueprints
    from routes import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    # Initialize SocketIO with app
    socketio.init_app(app, async_mode='threading', cors_allowed_origins="*")
    
    # Session middleware
    @app.before_request
    def make_session_permanent():
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=7)
    
    # Register a startup hook to ensure safe schema changes (runs in app context)
    def ensure_post_type_column():
        try:
            from sqlalchemy import text
            conn = db.engine.connect()
            try:
                res = conn.execute(text("PRAGMA table_info(posts);"))
                cols = [row[1] for row in res.fetchall()]
            finally:
                conn.close()

            if 'post_type' not in cols:
                try:
                    conn = db.engine.connect()
                    conn.execute(text("ALTER TABLE posts ADD COLUMN post_type VARCHAR(20) DEFAULT 'post';"))
                    conn.close()
                    try:
                        db.session.rollback()
                    except Exception:
                        pass
                    app.logger.info("Added missing 'post_type' column to posts table at startup.")
                except Exception as e:
                    app.logger.exception(f"Failed to add 'post_type' column at startup: {e}")
        except Exception as e:
            # Log and continue; do not prevent startup
            app.logger.debug(f"Could not perform startup schema check: {e}")

    # Run the schema check immediately inside an app context so it executes
    # reliably on startup across different Flask versions/environments.
    try:
        with app.app_context():
            ensure_post_type_column()
    except Exception:
        # If this fails, don't block app creation; log and continue.
        app.logger.debug('Startup schema check failed during create_app initialization')

    # Scheduler: daily cleanup of expired stories
    def purge_expired_stories():
        try:
            with app.app_context():
                from models import Story
                now = datetime.utcnow()
                expired = Story.query.filter(Story.expires_at <= now).all()
                if not expired:
                    app.logger.debug('No expired stories to purge')
                    return
                for s in expired:
                    try:
                        path = os.path.join(app.root_path, 'static', 'uploads', 'stories', s.media_filename)
                        if os.path.exists(path):
                            try:
                                os.remove(path)
                                app.logger.info(f'Removed story file: {path}')
                            except Exception as fe:
                                app.logger.warning(f'Failed to remove story file {path}: {fe}')
                        # delete DB row
                        from extensions import db
                        db.session.delete(s)
                    except Exception as e:
                        app.logger.exception(f'Error while purging story {s.id}: {e}')
                try:
                    from extensions import db
                    db.session.commit()
                    app.logger.info(f'Purged {len(expired)} expired stories')
                except Exception as ce:
                    db.session.rollback()
                    app.logger.exception('Failed to commit purge of expired stories')
        except Exception:
            app.logger.exception('Unexpected error during purge_expired_stories')

    try:
        scheduler = BackgroundScheduler()
        # Run once a day; start shortly after app startup
        scheduler.add_job(purge_expired_stories, 'interval', hours=24, next_run_time=datetime.utcnow() + timedelta(seconds=10))
        scheduler.start()
        # Ensure scheduler stops on application exit
        atexit.register(lambda: scheduler.shutdown(wait=False))
    except Exception:
        app.logger.exception('Failed to start BackgroundScheduler for story cleanup')

    return app

# Create app instance
app = create_app()


# Import models after creating app to avoid circular imports
with app.app_context():
    from models import User, Message

# ----------------- SocketIO Events -----------------

# Connect event
@socketio.on('connect')
def handle_connect():
    print(f"Client connected: {request.sid}")
    # Resolve user id from session or socket token
    def _get_socket_user_id():
        try:
            if 'user_id' in session:
                return session['user_id']
        except Exception:
            pass
        # fallback: token passed in query string (tab-token auth)
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'))
                return int(uid)
        except Exception:
            pass
        return None

    user_id = _get_socket_user_id()
    if user_id:
        join_room(str(user_id))
        try:
            user = User.query.get(user_id)
            if user:
                user.is_online = True
                db.session.commit()
                emit('user_online', {'user_id': user_id}, broadcast=True)
                current_app.logger.debug(f"socket connect: resolved uid={user_id} args={dict(request.args)} sid={request.sid}")
        except Exception:
            current_app.logger.exception('Failed to mark user online during socket connect')
        print(f"User {user_id} joined room {user_id}")

# Disconnect event
@socketio.on('disconnect')
def handle_disconnect():
    # Attempt to resolve user id from session or token
    def _get_socket_user_id():
        try:
            if 'user_id' in session:
                return session['user_id']
        except Exception:
            pass
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'))
                return int(uid)
        except Exception:
            pass
        return None

    uid = _get_socket_user_id()
    if uid:
        leave_room(str(uid))
        try:
            user = User.query.get(uid)
            if user:
                user.is_online = False
                user.last_seen = datetime.utcnow()
                db.session.commit()
                emit('user_offline', {'user_id': uid}, broadcast=True)
                current_app.logger.debug(f"socket disconnect: resolved uid={uid} args={dict(request.args)} sid={request.sid}")
        except Exception:
            current_app.logger.exception('Failed to mark user offline during socket disconnect')

# ----------------- SocketIO Messaging -----------------
# Exempt SocketIO events from CSRF
@csrf.exempt
@socketio.on('send_message')
def handle_send_message(data):
    # Allow authentication via Flask session OR tab token passed in socket query
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        emit('error', {'message': 'Unauthorized'})
        return
    try:
        message = Message(
            content=data['content'],
            sender_id=uid,
            receiver_id=data['receiver_id']
        )
        db.session.add(message)
        db.session.commit()
        
        # Emit to receiver
        emit('new_message', {
            'id': message.id,
            'content': message.content,
            'sender_id': message.sender_id,
            'receiver_id': message.receiver_id,
            'timestamp': message.timestamp.isoformat()
        }, room=str(data['receiver_id']))
        
        # Emit to sender for UI update
        emit('new_message', {
            'id': message.id,
            'content': message.content,
            'sender_id': message.sender_id,
            'receiver_id': message.receiver_id,
            'timestamp': message.timestamp.isoformat(),
            'is_own': True
        }, room=str(uid))
        
    except Exception as e:
        emit('error', {'message': str(e)})

@csrf.exempt
@socketio.on('typing')
def handle_typing(data):
    if 'user_id' not in session:
        return
    emit('user_typing', {
        'user_id': session['user_id'],
        'username': session.get('username', '')
    }, room=str(data['receiver_id']))

@csrf.exempt
@socketio.on('stop_typing')
def handle_stop_typing(data):
    if 'user_id' not in session:
        return
    emit('user_stop_typing', {
        'user_id': session['user_id']
    }, room=str(data['receiver_id']))

# ---------------------------------------------------

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        from routes import init_db
        init_db()
    # app.py
from flask import Flask, session, request
from config import Config
from extensions import db, mail, cache, migrate, socketio, csrf
from datetime import datetime, timedelta
from flask_wtf.csrf import CSRFProtect
from flask_socketio import emit, join_room, leave_room
from models import User, Message  # Make sure you have these models

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # Initialize extensions
    db.init_app(app)
    mail.init_app(app)
    cache.init_app(app)
    migrate.init_app(app, db)
    
    # Initialize CSRF protection
    csrf.init_app(app)
    
    # Register blueprints
    from routes import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    # Initialize SocketIO with app
    socketio.init_app(app, async_mode='threading', cors_allowed_origins="*", logger=True, engineio_logger=True)
    
    # Session middleware
    @app.before_request
    def make_session_permanent():
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=7)
    
    return app

# Create app instance
app = create_app()

# ----------------- SocketIO Events -----------------

# Connect event
@socketio.on('connect')
def handle_connect():
    print(f"Client connected: {request.sid}")

    def _get_socket_user_id():
        try:
            if 'user_id' in session:
                return session['user_id']
        except Exception:
            pass
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'))
                return int(uid)
        except Exception:
            pass
        return None

    user_id = _get_socket_user_id()
    if user_id:
        join_room(str(user_id))
        try:
            user = User.query.get(user_id)
            if user:
                user.is_online = True
                db.session.commit()
                emit('user_online', {'user_id': user_id}, broadcast=True)
        except Exception:
            current_app.logger.exception('Failed to mark user online during socket connect')
        print(f"User {user_id} joined room {user_id}")

# Disconnect event
@socketio.on('disconnect')
def handle_disconnect():
    print(f"Client disconnected: {request.sid}")

    def _get_socket_user_id():
        try:
            if 'user_id' in session:
                return session['user_id']
        except Exception:
            pass
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'))
                return int(uid)
        except Exception:
            pass
        return None

    uid = _get_socket_user_id()
    if uid:
        leave_room(str(uid))
        try:
            user = User.query.get(uid)
            if user:
                user.is_online = False
                user.last_seen = datetime.utcnow()
                db.session.commit()
                emit('user_offline', {'user_id': uid}, broadcast=True)
        except Exception:
            current_app.logger.exception('Failed to mark user offline during socket disconnect')

# Join event - for when a user explicitly joins their room
@socketio.on('join')
def handle_join(data):
    # resolve user id from session or token
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth') or (data or {}).get('token')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        return
    join_room(str(uid))
    print(f"User {uid} joined their room via join event")

# ----------------- SocketIO Messaging -----------------

# Exempt SocketIO events from CSRF
@csrf.exempt
@socketio.on('send_message')
def handle_send_message(data):
    # Allow authentication via Flask session OR tab token passed in socket query
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        current_app.logger.debug(f"send_message unauthorized attempt args={dict(request.args)} data={data}")
        emit('error', {'message': 'Unauthorized'})
        return
    try:
        current_app.logger.debug(f"handle_send_message: sender={uid} data={data}")
        message = Message(
            content=data['content'],
            sender_id=uid,
            receiver_id=data['receiver_id']
        )
        db.session.add(message)
        db.session.commit()
        
        # Emit to receiver
        payload = {
            'id': message.id,
            'content': message.content,
            'sender_id': message.sender_id,
            'receiver_id': message.receiver_id,
            'timestamp': message.timestamp.isoformat() if hasattr(message, 'timestamp') else datetime.utcnow().isoformat()
        }
        emit('new_message', payload, room=str(data['receiver_id']))
        # Backwards compatibility: some clients listen for 'receive_message'
        emit('receive_message', payload, room=str(data['receiver_id']))
        
        # Emit to sender for UI update
        payload_sender = dict(payload)
        payload_sender['is_own'] = True
        emit('new_message', payload_sender, room=str(uid))
        emit('receive_message', payload_sender, room=str(uid))
        
    except Exception as e:
        current_app.logger.exception('Error in handle_send_message')
        emit('error', {'message': str(e)})

@csrf.exempt
@socketio.on('typing')
def handle_typing(data):
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        return
    sender = User.query.get(uid)
    if not sender:
        return
    emit('typing', {
        'sender_id': uid,
        'sender_name': sender.username,
        'receiver_id': data['receiver_id']
    }, room=str(data['receiver_id']))

@csrf.exempt
@socketio.on('stop_typing')
def handle_stop_typing(data):
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        return
    emit('stop_typing', {
        'sender_id': uid,
        'receiver_id': data['receiver_id']
    }, room=str(data['receiver_id']))

# Message read receipt
@csrf.exempt
@socketio.on('message_read')
def handle_message_read(data):
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        return
    try:
        # Update messages as read in database
        Message.query.filter_by(
            sender_id=data['sender_id'],
            receiver_id=uid,
            read_at=None
        ).update({Message.read_at: datetime.utcnow()})
        db.session.commit()
        
        # Notify sender that messages were read
        emit('message_read', {
            'sender_id': data['sender_id'],
            'receiver_id': uid
        }, room=str(data['sender_id']))
        
    except Exception as e:
        print(f"Error updating read status: {e}")

# Load conversation history
@csrf.exempt
@socketio.on('load_conversation')
def handle_load_conversation(data):
    try:
        uid = session.get('user_id') if 'user_id' in session else None
    except Exception:
        uid = None
    if not uid:
        try:
            token = request.args.get('token') or request.args.get('auth')
            if token:
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                uid = int(serializer.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt')))
        except Exception:
            uid = None
    if not uid:
        emit('error', {'message': 'Unauthorized'})
        return
    try:
        user_id = uid
        other_user_id = data['user_id']
        
        # Get messages between these users
        messages = Message.query.filter(
            ((Message.sender_id == user_id) & (Message.receiver_id == other_user_id)) |
            ((Message.sender_id == other_user_id) & (Message.receiver_id == user_id))
        ).order_by(Message.timestamp.asc()).all()
        
        # Format messages for response
        messages_data = []
        for message in messages:
            messages_data.append({
                'id': message.id,
                'content': message.content,
                'sender_id': message.sender_id,
                'receiver_id': message.receiver_id,
                'timestamp': message.timestamp.isoformat(),
                'is_read': message.read_at is not None
            })
        
        emit('conversation_loaded', {
            'user_id': other_user_id,
            'messages': messages_data
        })
        
    except Exception as e:
        print(f"Error loading conversation: {e}")
        emit('error', {'message': 'Failed to load conversation'})

# ---------------------------------------------------

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        from routes import init_db
        init_db()
    
    print("Starting Flask application with SocketIO...")
    socketio.run(app, host='0.0.0.0', port=5002, debug=True)


@app.cli.command('cleanup-stories')
def cleanup_stories_cmd():
    """Delete expired stories and remove their files from disk."""
    from extensions import db
    try:
        from models import Story
    except Exception as e:
        print('Could not import Story model:', e)
        return

    with app.app_context():
        now = datetime.utcnow()
        expired = Story.query.filter(Story.expires_at <= now).all()
        if not expired:
            print('No expired stories found.')
            return

        removed = 0
        for s in expired:
            try:
                path = os.path.join(app.root_path, 'static', 'uploads', 'stories', s.media_filename)
                if os.path.exists(path):
                    try:
                        os.remove(path)
                        print(f'Removed file: {path}')
                    except Exception as fe:
                        print(f'Failed to remove file {path}: {fe}')
                db.session.delete(s)
                removed += 1
            except Exception as e:
                print(f'Error removing story {s.id}: {e}')

        try:
            db.session.commit()
            print(f'Deleted {removed} expired stories from DB.')
        except Exception as e:
            db.session.rollback()
            print('Failed to commit DB changes:', e)
