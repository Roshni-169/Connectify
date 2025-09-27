from extensions import socketio, db
from flask import request
from flask_login import current_user
from flask_socketio import join_room, emit
from models import User, Message, MessageReaction, Notification
from datetime import datetime

@socketio.on('connect')
def handle_connect():
    if current_user.is_authenticated:
        # Mark user as online
        current_user.is_online = True
        current_user.last_seen = datetime.utcnow()
        db.session.commit()

        # Join user to their personal room
        join_room(str(current_user.id))
        print(f'User {current_user.username} connected')

        # Notify friends about online status
        for friend in current_user.friends:
            emit('user_status', {
                'user_id': current_user.id,
                'is_online': True
            }, room=str(friend.id))

@socketio.on('disconnect')
def handle_disconnect():
    if current_user.is_authenticated:
        # Mark user as offline
        current_user.is_online = False
        current_user.last_seen = datetime.utcnow()
        db.session.commit()

        # Notify friends about offline status
        for friend in current_user.friends:
            emit('user_status', {
                'user_id': current_user.id,
                'is_online': False,
                'last_seen': current_user.last_seen.isoformat()
            }, room=str(friend.id))
        print(f'User {current_user.username} disconnected')

@socketio.on('private_message')
def handle_private_message(data):
    if not current_user.is_authenticated:
        return

    recipient_id = data.get('recipient_id')
    message_content = data.get('message')
    message_type = data.get('type', 'text')

    # Save message to database
    message = Message(
        content=message_content,
        sender_id=current_user.id,
        receiver_id=recipient_id,
        message_type=message_type
    )
    db.session.add(message)
    db.session.commit()

    # Prepare message data for emission
    message_data = {
        'id': message.id,
        'content': message.content,
        'sender_id': message.sender_id,
        'sender_name': current_user.username,
        'receiver_id': message.receiver_id,
        'timestamp': message.created_at.isoformat(),
        'type': message.message_type
    }

    # Emit to recipient
    emit('new_message', message_data, room=str(recipient_id))

    # Also emit to sender for their own chat
    emit('new_message', message_data, room=str(current_user.id))

    # Create notification for recipient if they're offline
    recipient = User.query.get(recipient_id)
    if not recipient.is_online:
        notification = Notification(
            user_id=recipient_id,
            message=f"New message from {current_user.username}",
            type='message',
            related_id=current_user.id
        )
        db.session.add(notification)
        db.session.commit()

@socketio.on('message_read')
def handle_message_read(data):
    if not current_user.is_authenticated:
        return

    message_id = data.get('message_id')
    message = Message.query.get(message_id)

    # Verify the current user is the recipient
    if message and message.receiver_id == current_user.id:
        message.read_at = datetime.utcnow()
        db.session.commit()

        # Notify sender that their message was read
        emit('message_read_status', {
            'message_id': message_id,
            'read_at': message.read_at.isoformat()
        }, room=str(message.sender_id))

@socketio.on('typing')
def handle_typing(data):
    if not current_user.is_authenticated:
        return

    recipient_id = data.get('recipient_id')
    is_typing = data.get('is_typing', False)

    # Notify recipient that sender is typing
    emit('user_typing', {
        'user_id': current_user.id,
        'username': current_user.username,
        'is_typing': is_typing
    }, room=str(recipient_id))
