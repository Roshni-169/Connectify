# app.py
from flask import Flask, session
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
    socketio.init_app(app, async_mode='threading', cors_allowed_origins="*")
    
    # Session middleware
    @app.before_request
    def make_session_permanent():
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=7)
    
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
    if 'user_id' in session:
        user_id = session['user_id']
        join_room(str(user_id))
        user = User.query.get(user_id)
        if user:
            user.is_online = True
            db.session.commit()
            emit('user_online', {'user_id': user_id}, broadcast=True)
        print(f"User {user_id} joined room {user_id}")

# Disconnect event
@socketio.on('disconnect')
def handle_disconnect():
    if 'user_id' in session:
        leave_room(str(session['user_id']))
        user = User.query.get(session['user_id'])
        if user:
            user.is_online = False
            user.last_seen = datetime.utcnow()
            db.session.commit()
            emit('user_offline', {'user_id': session['user_id']}, broadcast=True)

# ----------------- SocketIO Messaging -----------------
# Exempt SocketIO events from CSRF
@csrf.exempt
@socketio.on('send_message')
def handle_send_message(data):
    if 'user_id' not in session:
        emit('error', {'message': 'Unauthorized'})
        return
    try:
        message = Message(
            content=data['content'],
            sender_id=session['user_id'],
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
        }, room=str(session['user_id']))
        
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
    if 'user_id' in session:
        user_id = session['user_id']
        join_room(str(user_id))
        user = User.query.get(user_id)
        if user:
            user.is_online = True
            db.session.commit()
            emit('user_online', {'user_id': user_id}, broadcast=True)
        print(f"User {user_id} joined room {user_id}")

# Disconnect event
@socketio.on('disconnect')
def handle_disconnect():
    print(f"Client disconnected: {request.sid}")
    if 'user_id' in session:
        user_id = session['user_id']
        leave_room(str(user_id))
        user = User.query.get(user_id)
        if user:
            user.is_online = False
            user.last_seen = datetime.utcnow()
            db.session.commit()
            emit('user_offline', {'user_id': user_id}, broadcast=True)

# Join event - for when a user explicitly joins their room
@socketio.on('join')
def handle_join(data):
    if 'user_id' not in session:
        return
    
    user_id = session['user_id']
    join_room(str(user_id))
    print(f"User {user_id} joined their room via join event")

# ----------------- SocketIO Messaging -----------------

# Exempt SocketIO events from CSRF
@csrf.exempt
@socketio.on('send_message')
def handle_send_message(data):
    if 'user_id' not in session:
        emit('error', {'message': 'Unauthorized'})
        return
    
    try:
        # Create and save the message
        message = Message(
            content=data['content'],
            sender_id=session['user_id'],
            receiver_id=data['receiver_id'],
            timestamp=datetime.utcnow()
        )
        db.session.add(message)
        db.session.commit()
        
        # Get sender info
        sender = User.query.get(session['user_id'])
        
        # Prepare message data for emission
        message_data = {
            'id': message.id,
            'content': message.content,
            'sender_id': message.sender_id,
            'sender_name': sender.username,
            'receiver_id': message.receiver_id,
            'timestamp': message.timestamp.isoformat()
        }
        
        # Emit to receiver
        emit('receive_message', message_data, room=str(data['receiver_id']))
        
        # Also send to sender for UI update (with is_own flag for frontend)
        message_data['is_own'] = True
        emit('receive_message', message_data, room=str(session['user_id']))
        
        print(f"Message sent from {session['user_id']} to {data['receiver_id']}")
        
    except Exception as e:
        print(f"Error sending message: {e}")
        emit('error', {'message': 'Failed to send message'})

@csrf.exempt
@socketio.on('typing')
def handle_typing(data):
    if 'user_id' not in session:
        return
    
    # Get sender info
    sender = User.query.get(session['user_id'])
    if not sender:
        return
        
    emit('typing', {
        'sender_id': session['user_id'],
        'sender_name': sender.username,
        'receiver_id': data['receiver_id']
    }, room=str(data['receiver_id']))

@csrf.exempt
@socketio.on('stop_typing')
def handle_stop_typing(data):
    if 'user_id' not in session:
        return
        
    emit('stop_typing', {
        'sender_id': session['user_id'],
        'receiver_id': data['receiver_id']
    }, room=str(data['receiver_id']))

# Message read receipt
@csrf.exempt
@socketio.on('message_read')
def handle_message_read(data):
    if 'user_id' not in session:
        return
        
    try:
        # Update messages as read in database
        Message.query.filter_by(
            sender_id=data['sender_id'],
            receiver_id=session['user_id'],
            read_at=None
        ).update({Message.read_at: datetime.utcnow()})
        db.session.commit()
        
        # Notify sender that messages were read
        emit('message_read', {
            'sender_id': data['sender_id'],
            'receiver_id': session['user_id']
        }, room=str(data['sender_id']))
        
    except Exception as e:
        print(f"Error updating read status: {e}")

# Load conversation history
@csrf.exempt
@socketio.on('load_conversation')
def handle_load_conversation(data):
    if 'user_id' not in session:
        emit('error', {'message': 'Unauthorized'})
        return
        
    try:
        user_id = session['user_id']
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
    print("Starting Flask application with SocketIO...")
    socketio.run(app, host='0.0.0.0', port=5002, debug=True)
