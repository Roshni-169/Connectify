from extensions import socketio, db
from flask import request, current_app, g
from flask_login import current_user
from flask_socketio import join_room, emit
from models import User, Message, MessageReaction, Notification
from datetime import datetime
from itsdangerous import URLSafeTimedSerializer


def get_socket_user(max_age=3600):
    """Resolve the user for a socket connection.
    Priority: token in query / Authorization header -> session-backed current_user.
    Returns a User instance or None.
    """
    # cached per-request
    if getattr(g, 'socket_user', None):
        return g.socket_user

    token = request.args.get('token')
    if not token:
        auth = request.headers.get('Authorization', '')
        if auth and auth.lower().startswith('bearer '):
            token = auth.split(None, 1)[1]

    if token:
        try:
            s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            user_id = s.loads(token, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'), max_age=max_age)
            user = User.query.get(int(user_id))
            g.socket_user = user
            return user
        except Exception:
            return None

    # fallback to Flask-Login current_user (cookie session)
    return current_user

@socketio.on('connect')
def handle_connect():
    sid = getattr(request, 'sid', None)
    user = get_socket_user()
    if user:
        # Mark user as online
        user.is_online = True
        user.last_seen = datetime.utcnow()
        db.session.commit()

        # Join user to their personal room
        join_room(str(user.id))
        print(f'User connected via socket: id={user.id} username={user.username} sid={sid}')

        # Notify friends about online status
        for friend in user.friends:
            emit('user_status', {
                'user_id': user.id,
                'is_online': True
            }, room=str(friend.id))

@socketio.on('disconnect')
def handle_disconnect():
    sid = getattr(request, 'sid', None)
    user = get_socket_user()
    if user:
        # Mark user as offline
        user.is_online = False
        user.last_seen = datetime.utcnow()
        db.session.commit()

        # Notify friends about offline status
        for friend in user.friends:
            emit('user_status', {
                'user_id': user.id,
                'is_online': False,
                'last_seen': user.last_seen.isoformat()
            }, room=str(friend.id))
        print(f'User disconnected via socket: id={user.id} username={user.username} sid={sid}')
    else:
        # Log unauthenticated socket disconnects with sid for debugging
        print(f'Unauthenticated socket disconnected sid={sid}')

@socketio.on('private_message')
def handle_private_message(data):
    user = get_socket_user()
    if not user:
        return

    recipient_id = data.get('recipient_id')
    message_content = data.get('message')
    message_type = data.get('type', 'text')
    media_url = data.get('media_url')

    # Save message to database
    message = Message(
        content=message_content,
        sender_id=user.id,
        receiver_id=recipient_id,
        message_type=message_type,
        media_url=media_url
    )
    db.session.add(message)
    db.session.commit()

    # Prepare message data for emission
    message_data = {
        'id': message.id,
        'content': message.content,
        'sender_id': message.sender_id,
        'sender_name': user.username,
        'receiver_id': message.receiver_id,
        'timestamp': message.timestamp.isoformat(),
        'type': message.message_type,
        'media_url': message.media_url
    }

    # Emit to recipient
    emit('new_message', message_data, room=str(recipient_id))
    # backward-compatible: also emit 'receive_message' which client listens for
    emit('receive_message', message_data, room=str(recipient_id))

    # Also emit to sender for their own chat
    emit('new_message', message_data, room=str(user.id))
    emit('receive_message', message_data, room=str(user.id))

    # Create notification for recipient if they're offline
    recipient = User.query.get(recipient_id)
    if recipient and not recipient.is_online:
        notification = Notification(
            user_id=recipient_id,
            message=f"New message from {user.username}",
            type='message',
            related_id=user.id
        )
        db.session.add(notification)
        db.session.commit()

@socketio.on('message_read')
def handle_message_read(data):
    user = get_socket_user()
    if not user:
        return

    message_id = data.get('message_id')
    message = Message.query.get(message_id)

    # Verify the current user is the recipient
    if message and message.receiver_id == user.id:
        message.read_at = datetime.utcnow()
        db.session.commit()

        # Notify sender that their message was read
        emit('message_read_status', {
            'message_id': message_id,
            'read_at': message.read_at.isoformat()
        }, room=str(message.sender_id))

@socketio.on('typing')
def handle_typing(data):
    user = get_socket_user()
    if not user:
        return

    recipient_id = data.get('recipient_id')
    is_typing = data.get('is_typing', False)

    # Notify recipient that sender is typing
    emit('user_typing', {
        'user_id': user.id,
        'username': user.username,
        'is_typing': is_typing
    }, room=str(recipient_id))
