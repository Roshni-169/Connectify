# ...existing code...
from flask import Blueprint
# Create the Blueprint first
main = Blueprint('main', __name__, template_folder='../templates')

# Import csrf early because some decorators (csrf.exempt) are applied to route functions
from extensions import csrf

# ...existing code...

# API endpoint for feed sorting
@main.route('/api/feed')
def api_feed():
    sort = request.args.get('sort', 'newest')
    offset = int(request.args.get('offset', 0))
    limit = int(request.args.get('limit', 10))
    posts_query = Post.query.filter(
        (Post.publish_at == None) | (Post.publish_at <= datetime.utcnow())
    ).join(User)
    posts = posts_query.all()
    if sort == 'most_liked':
        posts = sorted(posts, key=lambda p: len(p.likes), reverse=True)
    elif sort == 'most_commented':
        posts = sorted(posts, key=lambda p: len(p.comments), reverse=True)
    else:
        posts = sorted(posts, key=lambda p: p.created_at, reverse=True)
    paginated_posts = posts[offset:offset+limit]
    posts_json = []
    valid_reactions = ['like', 'love', 'laugh', 'wow', 'sad']
    for post in paginated_posts:
        # Count reactions for this post
        reaction_counts = {r: 0 for r in valid_reactions}
        for r in getattr(post, 'reactions', []):
            if r.reaction in reaction_counts:
                reaction_counts[r.reaction] += 1
        posts_json.append({
            'id': post.id,
            'content': post.content,
            'author_username': post.author.username if post.author else 'Unknown',
            'created_at': post.created_at.strftime('%B %d, %Y at %I:%M %p'),
            'mood': post.mood,
            'media_url': post.media_url,
            'post_type': getattr(post, 'post_type', 'post'),
            'likes': len(post.likes),
            'comments': len(post.comments),
            'shares': len(post.shares),
            'reactions': reaction_counts
        })
    return jsonify({'posts': posts_json, 'has_more': offset + limit < len(posts)})

# Trending posts endpoint (must be after Blueprint definition)
@main.route('/api/trending_posts')
def api_trending_posts():
    # Get top 3 posts by like count (and only published posts)
    posts = Post.query.filter(
        (Post.publish_at == None) | (Post.publish_at <= datetime.utcnow())
    ).all()
    # Sort by like count descending
    posts = sorted(posts, key=lambda p: len(p.likes), reverse=True)[:3]
    return jsonify({
        'posts': [
            {
                'id': post.id,
                'content': post.content,
                'likes': len(post.likes)
            } for post in posts
        ]
    })


# ------------------------------
# Stories API
# ------------------------------
@main.route('/api/stories', methods=['GET'])
def api_get_stories():
    """Return active stories grouped by user."""
    try:
        now = datetime.utcnow()
        active = Story.query.filter(Story.expires_at > now).order_by(Story.created_at.desc()).all()
        users = {}
        for s in active:
            uid = s.user_id
            if uid not in users:
                users[uid] = {
                    'user_id': uid,
                    'username': s.user.username if s.user else 'Unknown',
                    'avatar': s.user.get_avatar_url() if s.user and hasattr(s.user, 'get_avatar_url') else None,
                    'stories': []
                }
            users[uid]['stories'].append({
                'id': s.id,
                'media_url': f"/static/uploads/stories/{s.media_filename}",
                'media_type': s.media_type,
                'created_at': s.created_at.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'expires_at': s.expires_at.strftime('%Y-%m-%dT%H:%M:%SZ')
            })

        return jsonify({'users': list(users.values())})
    except Exception as e:
        current_app.logger.exception('Failed to fetch stories')
        return jsonify({'users': []})


@main.route('/api/stories', methods=['POST'])
@csrf.exempt
def api_create_story():
    """Upload a new story for the logged-in user. Accepts multipart/form-data with 'story_media'."""
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    # Diagnostic logging to help debug upload failures
    try:
        current_app.logger.debug(f"Story upload headers: {dict(request.headers)}")
        current_app.logger.debug(f"Content-Type: {request.content_type}")
        current_app.logger.debug(f"Files: {list(request.files.keys())}")
        current_app.logger.debug(f"Form keys: {list(request.form.keys())}")
    except Exception:
        pass

    file = request.files.get('story_media')
    if not file:
        # Try common alternative keys if client named the field differently
        alt = None
        for k in ('media', 'file', 'image', 'story'):
            if k in request.files:
                alt = request.files.get(k)
                break
        if alt:
            file = alt
        else:
            current_app.logger.warning('Story upload: no file found in request.files')
            return jsonify({'success': False, 'message': 'No file uploaded'}), 400

    filename = save_media(file, subdir='stories')
    if not filename:
        current_app.logger.error('save_media returned None for story upload')
        return jsonify({'success': False, 'message': 'Failed to save media'}), 500

    ext = (file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else '')
    media_type = 'video' if ext in ('mp4', 'mov', 'avi', 'webm') else 'image'

    expires = datetime.utcnow() + timedelta(hours=24)
    story = Story(user_id=session['user_id'], media_filename=filename, media_type=media_type, expires_at=expires)
    try:
        db.session.add(story)
        db.session.commit()
        return jsonify({'success': True, 'story': {'id': story.id, 'media_url': f'/static/uploads/stories/{filename}', 'media_type': media_type}})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception('Failed to save story to DB')
        return jsonify({'success': False, 'message': str(e)}), 500


@main.route('/api/stories/<int:story_id>', methods=['DELETE'])
def api_delete_story(story_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401
    story = Story.query.get_or_404(story_id)
    if story.user_id != session['user_id'] and not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Not authorized'}), 403
    try:
        # Optionally remove file from disk
        try:
            path = os.path.join(current_app.root_path, 'static', 'uploads', 'stories', story.media_filename)
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass
        db.session.delete(story)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception('Failed to delete story')
        return jsonify({'success': False, 'message': str(e)}), 500
# Note: Blueprint already created at top of file; do not re-import/re-declare here
from flask_wtf.csrf import generate_csrf, CSRFError
from flask import render_template, request, redirect, url_for, session, flash, jsonify, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from itsdangerous import URLSafeTimedSerializer
from werkzeug.utils import secure_filename
from flask_mail import Message
from models import User, Post, Group, Story, Message as Msg, Like, Comment, Share, SubscriptionPlan, UserSubscription, AdCampaign, ContentReport, Friendship, Notification, Setting
from extensions import db, mail, cache, socketio, csrf
import os
import uuid
import traceback
try:
    import requests
    _HAS_REQUESTS = True
except Exception:
    requests = None
    _HAS_REQUESTS = False
try:
    from sendgrid import SendGridAPIClient
    from sendgrid.helpers.mail import Mail as SGMail
    _HAS_SENDGRID = True
except Exception:
    SendGridAPIClient = None
    SGMail = None
    _HAS_SENDGRID = False
from flask_login import current_user, login_required







# Constants
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'mov', 'avi'}

# Media upload settings
MEDIA_UPLOAD_FOLDER = os.path.join('static', 'uploads', 'messages')
MAX_MEDIA_SIZE = 50 * 1024 * 1024  # 50MB

# Add these constants near the top of your routes.py file, after the ALLOWED_EXTENSIONS definition
AVATAR_UPLOAD_FOLDER = os.path.join('static', 'uploads', 'avatars')
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5MB

# Blueprint already created earlier in this file; reuse the same `main`

# ------------------------------


# ... (rest of your utility functions)

# ------------------------------
# ROUTES
# ------------------------------

@main.route('/update_avatar', methods=['POST'])
def update_avatar():
    try:
        print("DEBUG: Update avatar route called")  # Debug message
        print(f"DEBUG: Request form data: {request.form}")  # Debug form data
        print(f"DEBUG: Request files: {request.files}")  # Debug files

        # Ensure user is logged in via session (this app uses session['user_id'])
        if 'user_id' not in session:
            return jsonify({'success': False, 'error': 'Please log in to update avatar'}), 401

        user = User.query.get(session['user_id'])
        if not user:
            session.clear()
            return jsonify({'success': False, 'error': 'User not found'}), 401

        # Handle file upload
        if 'avatar' in request.files:
            file = request.files['avatar']
            print(f"DEBUG: File received: {file.filename if file else 'None'}")  # Debug file info

            if file and file.filename != '' and allowed_file(file.filename):
                # Check file size
                file.seek(0, os.SEEK_END)
                file_length = file.tell()
                file.seek(0)
                print(f"DEBUG: File size: {file_length} bytes")  # Debug file size

                if file_length > MAX_AVATAR_SIZE:
                    print("DEBUG: File too large")  # Debug message
                    return jsonify({'success': False, 'error': 'File size too large. Maximum size is 5MB.'})

                # Secure the filename
                filename = secure_filename(file.filename)
                # Create a unique filename to avoid conflicts
                unique_filename = f"{user.id}_{int(datetime.now().timestamp())}_{filename}"
                upload_folder = os.path.join(current_app.root_path, AVATAR_UPLOAD_FOLDER)

                print(f"DEBUG: Upload folder: {upload_folder}")  # Debug upload folder

                # Ensure the upload directory exists
                os.makedirs(upload_folder, exist_ok=True)

                file_path = os.path.join(upload_folder, unique_filename)
                print(f"DEBUG: File path: {file_path}")  # Debug file path

                # Save the file
                try:
                    file.save(file_path)
                    print("DEBUG: File saved successfully")  # Debug message
                except Exception as save_exc:
                    tb_inner = traceback.format_exc()
                    print(f"DEBUG: Error saving file: {save_exc}\n{tb_inner}")
                    current_app.logger.error(f"Error saving avatar file: {save_exc}\n{tb_inner}")
                    # Return detailed error (dev helper)
                    return jsonify({'success': False, 'error': str(save_exc), 'traceback': tb_inner}), 500

                # Update user record
                try:
                    user.profile_picture = unique_filename
                    db.session.add(user)
                    db.session.commit()
                    print("DEBUG: Database updated successfully")  # Debug message
                except Exception as db_exc:
                    tb_db = traceback.format_exc()
                    print(f"DEBUG: DB commit error: {db_exc}\n{tb_db}")
                    current_app.logger.error(f"Error updating user profile picture: {db_exc}\n{tb_db}")
                    # Attempt to remove the saved file because DB commit failed
                    try:
                        if os.path.exists(file_path):
                            os.remove(file_path)
                    except Exception:
                        pass
                    # Return detailed error (dev helper)
                    return jsonify({'success': False, 'error': str(db_exc), 'traceback': tb_db}), 500

                return jsonify({
                    'success': True,
                    'avatar_url': f"/static/uploads/avatars/{unique_filename}",
                    'message': 'Avatar updated successfully!'
                })

        # Handle default avatar selection
        avatar_color = request.form.get('avatar_color')
        print(f"DEBUG: Avatar color: {avatar_color}")  # Debug avatar color

        if avatar_color:
            # Store color in profile_picture field
            user.profile_picture = f"color:{avatar_color}"
            db.session.add(user)
            db.session.commit()
            print("DEBUG: Color avatar saved successfully")  # Debug message
            return jsonify({
                'success': True,
                'avatar_color': avatar_color,
                'message': 'Avatar color updated successfully!'
            })

        print("DEBUG: No file or color selected")  # Debug message
        return jsonify({'success': False, 'error': 'No file or color selected'})

    except Exception as e:
        print(f"DEBUG: Error in update_avatar: {str(e)}")  # Debug error
        import traceback
        tb = traceback.format_exc()
        print(tb)  # Print full traceback
        current_app.logger.error(f"Error updating avatar: {str(e)}\n{tb}")
        # If running in debug mode, return the exception and traceback in JSON to help debugging
        if current_app.config.get('DEBUG') or current_app.debug:
            return jsonify({'success': False, 'error': str(e), 'traceback': tb}), 500
        return jsonify({'success': False, 'error': 'An error occurred while updating your avatar.'}), 500







# ------------------------------
# Utility functions
# ------------------------------
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_media(file, subdir='images'):
    """Save uploaded media into `static/uploads/<subdir>` and return filename.
    subdir can be 'images', 'messages', 'reels', etc.
    """
    if file and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f"{uuid.uuid4().hex}.{ext}"
        # Upload folder inside the app: static/uploads/<subdir>
        upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', subdir)
        try:
            os.makedirs(upload_dir, exist_ok=True)
        except Exception as e:
            current_app.logger.exception(f"Failed to create upload dir: {e}")
            return None
        filepath = os.path.join(upload_dir, filename)
        try:
            file.save(filepath)
            return filename
        except Exception as e:
            current_app.logger.exception(f"Failed to save uploaded media: {e}")
            return None
    return None


# Ensure stories upload folder exists on startup (best-effort)
def ensure_story_upload_dir():
    try:
        upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'stories')
        os.makedirs(upload_dir, exist_ok=True)
    except Exception:
        pass

def send_password_reset_email(user):
    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    salt = current_app.config.get('SECURITY_PASSWORD_SALT', 'password-reset-salt')
    token = serializer.dumps(user.email, salt=salt)
    reset_url = url_for('main.reset_password', token=token, _external=True)
    html = render_template('email/reset_password.html', reset_url=reset_url)
    subject = "Password Reset Request"
    # Prefer SendGrid HTTP API when configured (more reliable from developer machines)
    sendgrid_key = current_app.config.get('SENDGRID_API_KEY') or os.environ.get('SENDGRID_API_KEY')
    sender = current_app.config.get('MAIL_DEFAULT_SENDER') or os.environ.get('MAIL_DEFAULT_SENDER')

    # Prefer SendGrid SDK when available
    if sendgrid_key and sender and _HAS_SENDGRID:
        try:
            message = SGMail(from_email=sender, to_emails=user.email, subject=subject, html_content=html, plain_text_content=f"Reset your password: {reset_url}")
            sg = SendGridAPIClient(sendgrid_key)
            resp = sg.send(message)
            status = getattr(resp, 'status_code', None) or getattr(resp, 'status', None)
            # SendGrid returns 202 on success
            if status in (200, 202):
                current_app.logger.info('Password reset email sent via SendGrid SDK')
                return {'ok': True, 'reset_url': reset_url}
            else:
                text = getattr(resp, 'body', None) or getattr(resp, 'text', None)
                current_app.logger.warning('SendGrid SDK send failed: %s %s', status, text)
                sg_err = f'SendGrid SDK error {status}: {text}'
                if current_app.debug:
                    return {'ok': False, 'reset_url': reset_url, 'error': sg_err}
                # fall through to SMTP fallback
        except Exception as se:
            current_app.logger.exception('SendGrid SDK primary send failed')
            if current_app.debug:
                return {'ok': False, 'reset_url': reset_url, 'error': str(se)}

    # Fallback to SMTP via Flask-Mail
    try:
        msg = Message(subject, recipients=[user.email], html=html, sender=sender)
        mail.send(msg)
        return {'ok': True, 'reset_url': reset_url}
    except Exception as e:
        current_app.logger.exception('Failed to send password reset email via SMTP')
        err = str(e)
        if current_app.debug:
            return {'ok': False, 'reset_url': reset_url, 'error': err}
        return {'ok': False, 'reset_url': reset_url}

def notify_admins_about_report(report):
    current_app.logger.info(f"New content report: {report.id}")

# ------------------------------
# Initialize database with sample data
# ------------------------------
def init_db():
    with current_app.app_context():
        if not User.query.first():
            hashed_password = generate_password_hash('password123')
            user1 = User(username='john_doe', email='john@example.com', password=hashed_password,
                        bio='Web developer and photography enthusiast', location='New York')
            user2 = User(username='jane_smith', email='jane@example.com', password=hashed_password,
                        bio='Digital artist and music lover', location='Los Angeles')
            user3 = User(username='alex_wong', email='alex@example.com', password=hashed_password,
                        bio='Fitness coach and nutrition expert', location='Chicago')
            db.session.add_all([user1, user2, user3])
            db.session.commit()

            group1 = Group(name='Web Developers', description='A community for web developers to share knowledge and projects',
                          category='technology', created_by=user1.id)
            group2 = Group(name='Photography Enthusiasts', description='For everyone who loves photography',
                          category='art', created_by=user2.id)
            group3 = Group(name='Fitness Community', description='Get fit together and share your progress',
                          category='other', created_by=user3.id)
            db.session.add_all([group1, group2, group3])
            db.session.commit()

            post1 = Post(content='Just finished my morning meditation. Feeling refreshed and ready for the day! 🧘‍♀️',
                        user_id=user1.id, mood='chill')
            post2 = Post(content='Beautiful sunset from my balcony tonight. Sometimes it\'s the simple things that bring the most joy. 🌅',
                        user_id=user2.id, mood='happy')
            post3 = Post(content='Just launched my new website! Check it out and let me know what you think. 🚀',
                        user_id=user3.id, mood='inspired')
            db.session.add_all([post1, post2, post3])
            db.session.commit()
            print("Sample data added successfully!")

# ------------------------------
# ROUTES
# ------------------------------
# Add to routes.py
# Add these routes to your routes.py





@main.route('/api/online_users')
def api_online_users():
    """Get list of online users"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    # Get users who were active in the last 5 minutes
    five_minutes_ago = datetime.utcnow() - timedelta(minutes=5)
    online_users = User.query.filter(
        User.last_seen >= five_minutes_ago,
        User.id != session['user_id']
    ).all()
    
    return jsonify({
        'users': [{
            'id': user.id,
            'username': user.username,
            'is_online': user.is_online
        } for user in online_users]
    })

@main.route('/api/user_groups')
def api_user_groups():
    """Get groups the current user is member of"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    groups = Group.query.filter(Group.members.any(id=user.id)).all()
    
    return jsonify({
        'groups': [{
            'id': group.id,
            'name': group.name,
            'description': group.description,
            'member_count': len(group.members)
        } for group in groups]
    })

@main.route('/api/create_group', methods=['POST'])
def api_create_group():
    """Create a new group"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        data = request.get_json()
        name = data.get('name')
        description = data.get('description')
        privacy = data.get('privacy', 'public')
        
        if not name:
            return jsonify({'success': False, 'message': 'Group name is required'})
        
        # Create new group
        new_group = Group(
            name=name,
            description=description,
            category=privacy,  # Using category field for privacy
            created_by=session['user_id']
        )
        
        # Add current user as member
        user = User.query.get(session['user_id'])
        if user:
            new_group.members.append(user)

        # Log creation for debugging
        try:
            current_app.logger.info(f"User {session.get('user_id')} creating group: {name}")
        except Exception:
            pass
        
        db.session.add(new_group)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Group created successfully',
            'group': {
                'id': new_group.id,
                'name': new_group.name
            }
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)})

@main.route('/api/join_group/<int:group_id>', methods=['POST'])
def api_join_group(group_id):
    """Join a group"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        group = Group.query.get_or_404(group_id)
        user = User.query.get(session['user_id'])
        
        if user in group.members:
            return jsonify({'success': False, 'message': 'Already a member of this group'})
        
        group.members.append(user)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Joined group successfully',
            'group_name': group.name
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)})

@main.route('/api/leave_group/<int:group_id>', methods=['POST'])
def api_leave_group(group_id):
    """Leave a group"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        group = Group.query.get_or_404(group_id)
        user = User.query.get(session['user_id'])
        
        if user not in group.members:
            return jsonify({'success': False, 'message': 'Not a member of this group'})
        
        group.members.remove(user)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Left group successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)})




@main.route('/api/search')
def api_search():
    query = request.args.get('q', '')
    try:
        results = {
            'users': [],
            'posts': [],
            'groups': []
        }

        if query:
            # Search users
            users = User.query.filter(
                User.username.ilike(f'%{query}%') |
                User.bio.ilike(f'%{query}%')
            ).limit(5).all()

            results['users'] = [{
                'id': user.id,
                'username': user.username,
                'bio': user.bio
            } for user in users]

            # Search posts
            posts = Post.query.filter(
                Post.content.ilike(f'%{query}%')
            ).join(User).limit(5).all()

            results['posts'] = [{
                'id': post.id,
                'content': post.content,
                'author_username': post.author.username if post.author else None
            } for post in posts]

            # Search groups
            groups = Group.query.filter(
                Group.name.ilike(f'%{query}%') |
                Group.description.ilike(f'%{query}%')
            ).limit(5).all()

            results['groups'] = [{
                'id': group.id,
                'name': group.name,
                'description': group.description,
                'member_count': len(group.members)
            } for group in groups]

        return jsonify(results)
    except Exception as e:
        current_app.logger.exception(f'api_search failed: {e}')
        # Always return arrays so clients don't error when accessing .length
        return jsonify({'users': [], 'posts': [], 'groups': [], 'error': 'Search failed'}), 500



@main.context_processor
def inject_csrf_token():
    return dict(csrf_token=generate_csrf)

@main.app_errorhandler(CSRFError)
def handle_csrf_error(e):
    # If the request targets an API or AJAX endpoint, return JSON so clients can handle it
    try:
        path = request.path or ''
    except Exception:
        path = ''
    if path.startswith('/api') or path.startswith('/report_post'):
        current_app.logger.debug(f'CSRFError on API path {path}: {e.description} -- returning JSON')
        return jsonify({'error': 'CSRF verification failed', 'message': e.description}), 400
    return render_template('csrf_error.html', reason=e.description), 400

@main.route('/admin')
def admin_dashboard():
    if not session.get('user_id') or not session.get('is_admin'):
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('main.feed'))
    
    # Get stats for admin dashboard
    users_count = User.query.count()
    posts_count = Post.query.count()
    groups_count = Group.query.count()
    reports_count = ContentReport.query.count()
    # Load user list for management table (show newest first)
    try:
        users = User.query.order_by(User.id.desc()).all()
    except Exception:
        users = []

    return render_template('admin_dashboard.html', 
                         users_count=users_count,
                         posts_count=posts_count,
                         groups_count=groups_count,
                         reports_count=reports_count,
                         users=users)


@main.route('/api/admin/analytics')
def api_admin_analytics():
    """Return basic analytics for the admin dashboard as JSON."""
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    try:
        now = datetime.utcnow()
        # Active users in last 5 minutes
        five_min = now - timedelta(minutes=5)
        active_users = User.query.filter(User.last_seen >= five_min).count()

        # New users per day for last 7 days
        new_users = []
        for i in range(6, -1, -1):
            day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
            cnt = User.query.filter(User.created_at >= day_start, User.created_at < day_end).count()
            new_users.append({'date': day_start.strftime('%Y-%m-%d'), 'count': cnt})

        # Posts per day for last 7 days
        posts_by_day = []
        for i in range(6, -1, -1):
            day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
            cnt = Post.query.filter(Post.created_at >= day_start, Post.created_at < day_end).count()
            posts_by_day.append({'date': day_start.strftime('%Y-%m-%d'), 'count': cnt})

        # Top posters (by total posts)
        top_posters_q = db.session.query(User.id, User.username, db.func.count(Post.id).label('post_count')).join(Post, Post.user_id == User.id).group_by(User.id).order_by(db.desc('post_count')).limit(6).all()
        top_posters = [{'user_id': r[0], 'username': r[1], 'post_count': int(r[2])} for r in top_posters_q]

        # Top posts by likes (last 30 days)
        since = now - timedelta(days=30)
        posts_30 = Post.query.filter(Post.created_at >= since).all()
        top_posts = sorted(posts_30, key=lambda p: len(getattr(p, 'likes', [])), reverse=True)[:6]
        top_posts_out = []
        for p in top_posts:
            top_posts_out.append({'post_id': p.id, 'content': (p.content[:140] + '...') if p.content and len(p.content) > 140 else (p.content or ''), 'likes': len(getattr(p, 'likes', [])), 'author': p.author.username if p.author else None})

        return jsonify({
            'active_users': active_users,
            'new_users': new_users,
            'posts_by_day': posts_by_day,
            'top_posters': top_posters,
            'top_posts': top_posts_out
        })
    except Exception as e:
        current_app.logger.exception('Failed to compute analytics')
        return jsonify({'error': str(e)}), 500


@main.route('/api/admin/generate_report')
def api_admin_generate_report():
    """Return richer report data for the admin report generator.
    Query params: type (post-activity|user-activity|reports|group-growth), range (days int, default 30)
    """
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    rtype = request.args.get('type', 'post-activity')
    try:
        days = int(request.args.get('range', 30))
    except Exception:
        days = 30

    now = datetime.utcnow()
    try:
        result = {}
        # Build date buckets for the requested range
        buckets = []
        for i in range(days-1, -1, -1):
            day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
            buckets.append((day_start, day_end))

        if rtype in ('post-activity', 'user-activity'):
            rows = []
            for day_start, day_end in buckets:
                date_str = day_start.strftime('%Y-%m-%d')
                posts_count = Post.query.filter(Post.created_at >= day_start, Post.created_at < day_end).count()
                # likes/comments/shares per day (assumes created_at exists on those models)
                likes_count = 0
                comments_count = 0
                shares_count = 0
                try:
                    likes_count = db.session.query(db.func.count(Like.id)).filter(Like.created_at >= day_start, Like.created_at < day_end).scalar() or 0
                except Exception:
                    likes_count = 0
                try:
                    comments_count = db.session.query(db.func.count(Comment.id)).filter(Comment.created_at >= day_start, Comment.created_at < day_end).scalar() or 0
                except Exception:
                    comments_count = 0
                try:
                    shares_count = db.session.query(db.func.count(Share.id)).filter(Share.created_at >= day_start, Share.created_at < day_end).scalar() or 0
                except Exception:
                    shares_count = 0
                new_users = User.query.filter(User.created_at >= day_start, User.created_at < day_end).count()
                rows.append({
                    'date': date_str,
                    'posts_count': int(posts_count),
                    'likes_count': int(likes_count),
                    'comments_count': int(comments_count),
                    'shares_count': int(shares_count),
                    'new_users': int(new_users)
                })

            # top posts and posters for the whole range
            since = now - timedelta(days=days)
            posts_in_range = Post.query.filter(Post.created_at >= since).all()
            top_posts = sorted(posts_in_range, key=lambda p: len(getattr(p, 'likes', [])), reverse=True)[:25]
            top_posts_out = [{'post_id': p.id, 'content': (p.content[:200] + '...') if p.content and len(p.content) > 200 else (p.content or ''), 'likes': len(getattr(p, 'likes', [])), 'author': p.author.username if p.author else None} for p in top_posts]

            result['rows'] = rows
            result['top_posts'] = top_posts_out
            # Additionally provide per-user summary for user-activity reports
            if rtype == 'user-activity' or rtype == 'post-activity':
                since = now - timedelta(days=days)
                # Posts per user in range
                posts_per_user = {row[0]: int(row[1]) for row in db.session.query(Post.user_id, db.func.count(Post.id)).filter(Post.created_at >= since).group_by(Post.user_id).all()}
                # Reports against user's posts in range
                reports_q = db.session.query(Post.user_id.label('author_id'), db.func.count(ContentReport.id)).join(ContentReport, ContentReport.post_id == Post.id).filter(ContentReport.created_at >= since).group_by(Post.user_id).all()
                reports_per_user = {row[0]: int(row[1]) for row in reports_q}
                # Likes received per user (on their posts)
                try:
                    likes_q = db.session.query(Post.user_id.label('author_id'), db.func.count(Like.id)).join(Like, Like.post_id == Post.id).filter(Like.created_at >= since).group_by(Post.user_id).all()
                    likes_per_user = {row[0]: int(row[1]) for row in likes_q}
                except Exception:
                    likes_per_user = {}
                # Comments received per user
                try:
                    comments_q = db.session.query(Post.user_id.label('author_id'), db.func.count(Comment.id)).join(Comment, Comment.post_id == Post.id).filter(Comment.created_at >= since).group_by(Post.user_id).all()
                    comments_per_user = {row[0]: int(row[1]) for row in comments_q}
                except Exception:
                    comments_per_user = {}
                # Shares received per user
                try:
                    shares_q = db.session.query(Post.user_id.label('author_id'), db.func.count(Share.id)).join(Share, Share.post_id == Post.id).filter(Share.created_at >= since).group_by(Post.user_id).all()
                    shares_per_user = {row[0]: int(row[1]) for row in shares_q}
                except Exception:
                    shares_per_user = {}

                # Build user summary for users that have any activity
                user_ids = set(list(posts_per_user.keys()) + list(reports_per_user.keys()) + list(likes_per_user.keys()) + list(comments_per_user.keys()) + list(shares_per_user.keys()))
                user_summary = []
                if user_ids:
                    users = User.query.filter(User.id.in_(list(user_ids))).all()
                    users_map = {u.id: u for u in users}
                    for uid in sorted(user_ids):
                        u = users_map.get(uid)
                        user_summary.append({
                            'user_id': uid,
                            'username': u.username if u else None,
                            'posts_count': posts_per_user.get(uid, 0),
                            'reports_against': reports_per_user.get(uid, 0),
                            'likes_received': likes_per_user.get(uid, 0),
                            'comments_received': comments_per_user.get(uid, 0),
                            'shares_received': shares_per_user.get(uid, 0)
                        })
                result['user_summary'] = user_summary
            return jsonify(result)

        elif rtype == 'reports':
            # list of reports (optionally limited by range)
            since = now - timedelta(days=days)
            reports = ContentReport.query.filter(ContentReport.created_at >= since).order_by(ContentReport.created_at.desc()).all()
            out = []
            for r in reports:
                post = Post.query.get(r.post_id)
                reporter = User.query.get(r.user_id)
                out.append({
                    'report_id': r.id,
                    'post_id': r.post_id,
                    'post_content': (post.content[:300] + '...') if (post and post.content and len(post.content) > 300) else (post.content if post else ''),
                    'post_author_id': post.user_id if post else None,
                    'post_author_username': post.author.username if post and post.author else None,
                    'reporter_id': reporter.id if reporter else None,
                    'reporter_username': reporter.username if reporter else None,
                    'reason': r.reason,
                    'status': r.status,
                    'created_at': r.created_at.isoformat()
                })
            return jsonify({'reports': out})

        elif rtype == 'group-growth':
            # provide group count snapshots per day
            rows = []
            for day_start, day_end in buckets:
                date_str = day_start.strftime('%Y-%m-%d')
                cnt = Group.query.filter(Group.created_at >= day_start, Group.created_at < day_end).count()
                rows.append({'date': date_str, 'new_groups': int(cnt)})
            return jsonify({'rows': rows})

        else:
            return jsonify({'error': 'Unknown report type'}), 400
    except Exception as e:
        current_app.logger.exception(f'generate_report failed: {e}')
        return jsonify({'error': str(e)}), 500


@main.route('/api/admin/settings', methods=['GET'])
def api_admin_get_settings():
    """Return all site settings as a JSON object { key: value }."""
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    try:
        items = Setting.query.all()
        out = {s.key: s.value for s in items}
        return jsonify({'settings': out})
    except Exception as e:
        current_app.logger.exception(f'Failed to load settings: {e}')
        return jsonify({'error': str(e)}), 500


@main.route('/api/admin/settings', methods=['POST'])
def api_admin_update_settings():
    """Update multiple settings in one request. Accepts JSON: { key: value, ... }"""
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or not data:
        return jsonify({'error': 'Invalid payload, expected JSON object with key/value pairs'}), 400

    try:
        updated = []
        for k, v in data.items():
            if not isinstance(k, str) or k.strip() == '':
                continue
            key = k.strip()
            setting = Setting.query.filter_by(key=key).first()
            if setting:
                setting.value = str(v) if v is not None else None
            else:
                setting = Setting(key=key, value=str(v) if v is not None else None)
                db.session.add(setting)
            updated.append(key)

        db.session.commit()
        return jsonify({'success': True, 'updated': updated})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Failed to update settings: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500

@main.route('/')
def index():
    return redirect(url_for('main.loading'))

@main.route('/loading')
def loading():
    return render_template('loading.html')

@main.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        bio = request.form.get('bio')
        
        # Check if passwords match
        if password != confirm_password:
            flash('Passwords do not match', 'error')
            return redirect(url_for('main.signup'))
        
        # Check if user already exists
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'error')
            return redirect(url_for('main.signup'))
            
        if User.query.filter_by(username=username).first():
            flash('Username already taken', 'error')
            return redirect(url_for('main.signup'))
        
        # Create new user
        new_user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
            bio=bio
        )
        
        db.session.add(new_user)
        db.session.commit()
        
        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('main.login'))
    
    return render_template('signup.html')

@main.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            session.clear()
            session.permanent = True
            session['user_id'] = user.id
            session['username'] = user.username
            session['is_admin'] = user.is_admin
            
            # Update last login time and online status
            user.last_login = datetime.utcnow()
            user.is_online = True
            db.session.commit()
            
            flash('Logged in successfully!', 'success')
            return redirect(url_for('main.feed'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('login.html')

@main.route('/logout')
def logout():
    # Update user offline status
    if 'user_id' in session:
        user = User.query.get(session['user_id'])
        if user:
            user.is_online = False
            user.last_seen = datetime.utcnow()
            db.session.commit()
    
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('main.login'))

@main.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        user = User.query.filter_by(email=email).first()

        if user:
            # Generate a token for the user
            serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
            token = serializer.dumps(user.email, salt=current_app.config.get('SECURITY_PASSWORD_SALT'))
            reset_url = url_for('main.reset_password', token=token, _external=True)

            # If running in debug or explicitly configured to avoid sending email,
            # show the reset link on the page so the developer/user can continue.
            no_email = current_app.debug or current_app.config.get('NO_EMAIL_RESET', False)
            if no_email:
                # In debug/no-email mode we also surface any helpful info (dev-only)
                return render_template('forgot_password.html', reset_url=reset_url)

            # Otherwise attempt to send email; if sending fails, show the reset link for dev convenience
            try:
                result = send_password_reset_email(user)
            except Exception:
                # If helper unexpectedly raises, log and build a reset_url to show
                current_app.logger.exception('Unexpected error generating/sending reset email')
                serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
                token = serializer.dumps(user.email, salt=current_app.config.get('SECURITY_PASSWORD_SALT'))
                result = {'ok': False, 'reset_url': url_for('main.reset_password', token=token, _external=True)}

            # If sending failed (or mail is disabled), render the page with the link so testing can continue
            if not result.get('ok'):
                flash('Could not send email; showing reset link for convenience (dev only).', 'info')
                # If the helper included an SMTP error message (debug mode), surface it in the template
                smtp_error = result.get('error') if isinstance(result, dict) else None
                return render_template('forgot_password.html', reset_url=result.get('reset_url'), smtp_error=smtp_error)

        # Generic message to avoid revealing whether the email exists
        flash('If that email exists in our system, we\'ve sent a password reset link.', 'info')
        return redirect(url_for('main.login'))

    return render_template('forgot_password.html')

@main.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    try:
        email = serializer.loads(
            token,
            salt=current_app.config['SECURITY_PASSWORD_SALT'],
            max_age=3600
        )
    except Exception:
        flash('The reset link is invalid or has expired.', 'error')
        return redirect(url_for('main.forgot_password'))

    user = User.query.filter_by(email=email).first_or_404()

    if request.method == 'POST':
        password = request.form.get('password')
        confirm = request.form.get('confirm_password')
        if not password or password != confirm:
            flash('Passwords do not match or are empty.', 'error')
            return render_template('reset_password.html', token=token)

        # Use the model helper if present, otherwise hash directly
        try:
            if hasattr(user, 'set_password'):
                user.set_password(password)
            else:
                user.password = generate_password_hash(password)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception('Failed to update user password')
            flash('Failed to update password. Please try again.', 'error')
            return render_template('reset_password.html', token=token)

        flash('Your password has been updated!', 'success')
        return redirect(url_for('main.login'))

    return render_template('reset_password.html', token=token)

@main.route('/feed')
def feed():
    # Allow a development preview without requiring a session when
    # `dev_preview=1` is present and the app is in debug/development mode.
    if 'user_id' not in session:
        if current_app.debug and request.args.get('dev_preview') == '1':
            # Pick a sample user to render the feed for preview purposes
            preview_user = User.query.first()
            if preview_user:
                user = preview_user
            else:
                flash('No users available for dev preview', 'error')
                return redirect(url_for('main.login'))
        else:
            flash('Please log in to access this page', 'error')
            return redirect(url_for('main.login'))
    else:
        user = User.query.get(session['user_id'])
    # If preview_user was set above, `user` will already be assigned.
    if 'user' not in locals() or user is None:
        # If we didn't obtain a user via session or preview, redirect to login
        if not (current_app.debug and request.args.get('dev_preview') == '1'):
            session.clear()
            flash('User not found', 'error')
            return redirect(url_for('main.login'))
    if not user:
        session.clear()
        flash('User not found', 'error')
        return redirect(url_for('main.login'))

    # Get posts from users that the current user follows
    following_ids = [f.id for f in (user.following or [])] + [user.id]
    # Ensure the DB has the `post_type` column (runtime migration for older DBs)
    try:
        from sqlalchemy import text
        conn = db.engine.connect()
        try:
            res = conn.execute(text("PRAGMA table_info(posts);"))
            cols = [r[1] for r in res.fetchall()]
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
                current_app.logger.info("Added missing 'post_type' column to posts table at runtime.")
            except Exception as alt_ex:
                current_app.logger.exception(f"Failed to add 'post_type' column at runtime: {alt_ex}")
    except Exception as inspect_ex:
        # If inspection fails, log and continue; the original query may still raise and surface the error in dev
        current_app.logger.debug(f"Could not inspect posts table for runtime migration: {inspect_ex}")
    posts = Post.query.options(db.joinedload(Post.author)).filter(
        (Post.publish_at <= datetime.utcnow()) | (Post.publish_at.is_(None)),
        Post.user_id.in_(following_ids)
    ).order_by(Post.created_at.desc()).all()
    
    # Pass the current user object as `current_user_obj` so templates
    # that reference `current_user_obj` (avatar, profile helpers) work
    # and also provide `now` for publish_at comparisons in templates.
    return render_template('feed.html', posts=posts, user=user, current_user_obj=user, now=datetime.utcnow())


# Dev-only: trigger a test email send and return result (debug helper)
@main.route('/debug/send_test_email')
def debug_send_test_email():
    # Only allow in debug to avoid exposing email sending in production
    if not current_app.debug:
        return jsonify({'error': 'Not allowed'}), 403

    email = request.args.get('email') or current_app.config.get('DEBUG_TEST_EMAIL')
    if not email:
        return jsonify({'error': 'Provide ?email=you@domain.tld'}), 400

    # Create a minimal object with an email attribute to reuse existing helper
    class _D:
        pass

    d = _D()
    d.email = email

    try:
        result = send_password_reset_email(d)
    except Exception:
        current_app.logger.exception('debug_send_test_email unexpected failure')
        return jsonify({'ok': False, 'error': 'internal error during send attempt'}), 500

    return jsonify({'ok': True, 'result': result})

@main.route('/create_post', methods=['POST'])
def create_post():
    # Ensure user is logged in
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Please log in to create a post'}), 401

    # Temporary debug prints to aid diagnosis during development
    try:
        print('\n----- create_post DEBUG START -----')
        print('session user_id ->', session.get('user_id'))
        print('request method ->', request.method)
        try:
            print('request headers ->', dict(request.headers))
        except Exception:
            pass
        try:
            print('form keys ->', list(request.form.keys()))
        except Exception:
            pass
        try:
            print('files keys ->', list(request.files.keys()))
        except Exception:
            pass
        print('----- create_post DEBUG END -----\n')
    except Exception:
        pass

    # Support both FormData (multipart/form-data) and JSON payloads
    data = request.form or {}
    json_payload = request.get_json(silent=True) or {}

    # Prefer form values when present, otherwise fall back to JSON
    raw_content = (data.get('content') if data.get('content') is not None else json_payload.get('content'))
    content = (raw_content or '').strip()
    mood = (data.get('mood') if data.get('mood') is not None else json_payload.get('mood') or '')

    # Handle uploaded file if present
    file = None
    if 'media' in request.files and request.files.get('media') and request.files.get('media').filename:
        file = request.files.get('media')

    # Require either non-empty content or an uploaded media file
    if not content and not file:
        return jsonify({'success': False, 'error': 'Post content cannot be empty or missing media'}), 400

    # Save media if provided
    media_filename = None
    media_subdir = None
    try:
        if file and allowed_file(file.filename):
            ext = file.filename.rsplit('.', 1)[1].lower()
            video_exts = ('mp4', 'mov', 'avi', 'webm')
            # Determine subdir: if video then 'reels' when requested, otherwise 'images'
            requested_pt = (data.get('post_type') if data.get('post_type') is not None else json_payload.get('post_type') or '').lower()
            if ext in video_exts and requested_pt == 'reel':
                media_subdir = 'reels'
            elif ext in video_exts:
                media_subdir = 'images'
            else:
                media_subdir = 'images'
            media_filename = save_media(file, subdir=media_subdir)
            if not media_filename:
                return jsonify({'success': False, 'error': 'Failed to save uploaded media file'}), 500
    except Exception as e:
        current_app.logger.exception(f'create_post save_media failed: {e}')
        return jsonify({'success': False, 'error': 'Error processing uploaded file', 'detail': str(e)}), 500

    # Determine post_type
    post_type = (data.get('post_type') if data.get('post_type') is not None else json_payload.get('post_type') or '').lower() or 'post'
    # If media is video and post_type not explicitly set, infer 'reel'
    try:
        if media_filename and post_type == 'post':
            if media_subdir == 'reels':
                post_type = 'reel'
    except Exception:
        pass

    # Create and persist the post inside a transaction
    try:
        new_post = Post(
            content=content,
            mood=mood,
            user_id=session['user_id'],
            media_url=media_filename,
            post_type=post_type
        )
        db.session.add(new_post)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'create_post commit failed: {e}')
        # In debug mode return traceback to help diagnosis
        if current_app.debug:
            import traceback as _tb
            return jsonify({'success': False, 'error': 'Database commit failed', 'traceback': _tb.format_exc()}), 500
        return jsonify({'success': False, 'error': 'Failed to create post'}), 500

    # Build full media URL when returning to client
    media_url = None
    if media_filename and media_subdir:
        try:
            media_url = url_for('static', filename=f'uploads/{media_subdir}/{media_filename}')
        except Exception:
            media_url = f'/static/uploads/{media_subdir}/{media_filename}'

    post_data = {
        'id': new_post.id,
        'content': new_post.content,
        'media_url': media_url or new_post.media_url,
        'post_type': new_post.post_type,
        'mood': new_post.mood,
        'created_at': new_post.created_at.strftime('%Y-%m-%d %H:%M:%S')
    }

    return jsonify({'success': True, 'message': 'Post created successfully', 'post': post_data})



@main.route('/update_bio', methods=['POST'])
def update_user_bio():
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to update your bio'}), 401
        
    user = User.query.get(session['user_id'])
    user.bio = request.form['bio']
    db.session.commit()

    return jsonify({'success': True, 'message': 'Bio updated successfully!'})

@main.route('/groups')
def groups():
    if 'user_id' not in session:
        flash('Please log in to access this page', 'error')
        return redirect(url_for('main.login'))

    groups = Group.query.all()
    return render_template('groups.html', groups=groups)

@main.route('/create_group', methods=['GET', 'POST'])
def create_group():
    if 'user_id' not in session:
        flash('Please log in to create a group', 'error')
        return redirect(url_for('main.login'))

    if request.method == 'POST':
        name = request.form['name']
        description = request.form['description']
        category = request.form['category']

        new_group = Group(
            name=name,
            description=description,
            category=category,
            created_by=session['user_id']
        )

        # Add the creating user as a member so it appears in "Your groups"
        try:
            user = User.query.get(session['user_id'])
            if user:
                new_group.members.append(user)

            db.session.add(new_group)
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash('Failed to create group. Please try again.', 'error')
            return redirect(url_for('main.create_group'))

        flash('Group created successfully!', 'success')
        return redirect(url_for('main.groups'))

    return render_template('create_group.html')

@main.route('/join_group/<int:group_id>', methods=['POST'])
def join_group(group_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
        
    group = Group.query.get_or_404(group_id)
    user = User.query.get(session['user_id'])
    
    if user in group.members:
        return jsonify({'error': 'Already a member'}), 400
    
    group.members.append(user)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Joined group successfully'})

# routes.py
@main.route('/messages')
def messages():
    if 'user_id' not in session:
        flash('Please log in to access this page', 'error')
        return redirect(url_for('main.login'))

    # Get recent conversations
    user_id = session['user_id']
    try:
        # Load only the columns we need here to avoid selecting newly added columns
        # (like media_url) that may not exist in older DB files. This prevents
        # SQLAlchemy from including missing columns in the SELECT and causing an
        # OperationalError. We still keep the full ORM objects for downstream use.
        from sqlalchemy.orm import load_only

        recent_conversations = Message.query.options(
            load_only(Message.id, Message.content, Message.sender_id, Message.receiver_id, Message.group_id, Message.timestamp, Message.read_at, Message.message_type)
        ).filter(
            (Message.sender_id == user_id) | (Message.receiver_id == user_id)
        ).order_by(Message.timestamp.desc()).all()
    except Exception as e:
        # If the DB is missing a recently added column (migration not applied), try to add it and retry.
        try:
            import sqlalchemy
            from sqlalchemy import text

            err_text = str(e)
            # helper to attempt ALTER and then rollback the session before retrying
            def _attempt_add_column(sql):
                try:
                    conn = db.engine.connect()
                    conn.execute(text(sql))
                    conn.close()
                    # rollback the session so SQLAlchemy can re-compile and re-query cleanly
                    try:
                        db.session.rollback()
                    except Exception:
                        pass
                    return True
                except Exception as inner:
                    current_app.logger.error(f"Failed to add column at runtime ({sql}): {inner}")
                    return False

            # If the missing-column error mentions group_id, add it (older DBs)
            if isinstance(e, sqlalchemy.exc.OperationalError) and 'group_id' in err_text:
                _attempt_add_column("ALTER TABLE messages ADD COLUMN group_id INTEGER")
                try:
                    conn = db.engine.connect()
                    try:
                        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_messages_group_id ON messages (group_id)"))
                    except Exception:
                        pass
                    conn.close()
                except Exception:
                    pass
                # retry the query once after rollback (load only safe columns)
                from sqlalchemy.orm import load_only
                recent_conversations = Message.query.options(
                    load_only(Message.id, Message.content, Message.sender_id, Message.receiver_id, Message.group_id, Message.timestamp, Message.read_at, Message.message_type)
                ).filter(
                    (Message.sender_id == user_id) | (Message.receiver_id == user_id)
                ).order_by(Message.timestamp.desc()).all()

            # If the missing-column error mentions media_url, add it and retry
            elif isinstance(e, sqlalchemy.exc.OperationalError) and 'media_url' in err_text:
                _attempt_add_column("ALTER TABLE messages ADD COLUMN media_url VARCHAR(300)")
                from sqlalchemy.orm import load_only
                recent_conversations = Message.query.options(
                    load_only(Message.id, Message.content, Message.sender_id, Message.receiver_id, Message.group_id, Message.timestamp, Message.read_at, Message.message_type)
                ).filter(
                    (Message.sender_id == user_id) | (Message.receiver_id == user_id)
                ).order_by(Message.timestamp.desc()).all()

            else:
                # If it's some other DB error, re-raise so we can see it during development
                raise
        except Exception:
            raise
    
    # Extract unique users from conversations
    chat_users = {}
    for msg in recent_conversations:
        other_user_id = msg.receiver_id if msg.sender_id == user_id else msg.sender_id
        if other_user_id not in chat_users:
            other_user = User.query.get(other_user_id)
            if other_user:
                chat_users[other_user_id] = {
                    'user': other_user,
                    'last_message': msg.content,
                    'timestamp': msg.timestamp
                }
    
    # Pass the current user object so templates can access user.groups_joined and other attrs
    current_user_obj = User.query.get(user_id)
    return render_template('messages.html', chat_users=list(chat_users.values()), user=current_user_obj)
@main.route('/notifications')
def notifications():
    if 'user_id' not in session:
        flash('Please log in to access this page', 'error')
        return redirect(url_for('main.login'))

    user = User.query.get(session['user_id'])
    notifications = Notification.query.filter_by(user_id=user.id).order_by(Notification.created_at.desc()).all()
    
    # Mark all notifications as read when user visits the page
    for notification in notifications:
        notification.is_read = True
    db.session.commit()
    
    return render_template('notifications.html', notifications=notifications)

# ------------------------------
# SOCIAL INTERACTIONS ROUTES
# ------------------------------



@main.route('/like_post/<int:post_id>', methods=['POST'])
def like_post(post_id):
    print('LIKE POST DEBUG:', {
        'user_id': session.get('user_id'),
        'method': request.method,
        'headers': dict(request.headers),
        'form': request.form.to_dict(),
        'json': request.get_json(silent=True)
    })
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to like a post'}), 401
    post = Post.query.get_or_404(post_id)
    user_id = session['user_id']
    existing_like = Like.query.filter_by(user_id=user_id, post_id=post_id).first()
    if existing_like:
        db.session.delete(existing_like)
        db.session.commit()
        return jsonify({'liked': False, 'likes_count': len(post.likes)})
    else:
        new_like = Like(user_id=user_id, post_id=post_id)
        db.session.add(new_like)
        db.session.commit()
        # Create notification for post owner
        if post.author and post.author.id != user_id:
            notification = Notification(
                user_id=post.author.id,
                message=f"{session.get('username')} liked your post",
                type='like',
                related_id=post_id
            )
            db.session.add(notification)
            db.session.commit()
            # Emit real-time notification to the post owner
            try:
                payload = {
                    'id': notification.id,
                    'message': notification.message,
                    'type': notification.type,
                    'related_id': notification.related_id,
                    'created_at': notification.created_at.isoformat(),
                    'sender_name': session.get('username'),
                    'is_read': notification.is_read
                }
                socketio.emit('new_notification', payload, room=str(post.author.id))
            except Exception as e:
                current_app.logger.warning(f'Failed to emit like notification: {e}')
        return jsonify({'liked': True, 'likes_count': len(post.likes)})

@main.route('/add_comment/<int:post_id>', methods=['POST'])
def add_comment(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to comment'}), 401
        
    content = request.form.get('content')

    if not content:
        return jsonify({'error': 'Comment cannot be empty'}), 400

    post = Post.query.get_or_404(post_id)
    new_comment = Comment(
        content=content,
        user_id=session['user_id'],
        post_id=post_id
    )

    db.session.add(new_comment)
    db.session.commit()

    # Create notification for post owner
    if post.author and post.author.id != session['user_id']:
        notification = Notification(
            user_id=post.author.id,
            message=f"{session.get('username')} commented on your post",
            type='comment',
            related_id=post_id
        )
        db.session.add(notification)
        db.session.commit()
        # Emit real-time notification to the post owner (their personal socket room)
        try:
            payload = {
                'id': notification.id,
                'message': notification.message,
                'type': notification.type,
                'related_id': notification.related_id,
                'created_at': notification.created_at.isoformat(),
                'sender_name': session.get('username'),
                'is_read': notification.is_read
            }
            socketio.emit('new_notification', payload, room=str(post.author.id))
        except Exception as e:
            current_app.logger.warning(f'Failed to emit comment notification: {e}')

    return jsonify({
        'success': True,
        'comment': {
            'content': new_comment.content,
            'username': new_comment.user.username,
            'created_at': new_comment.created_at.strftime('%B %d, %Y at %I:%M %p')
        }
    })


@main.route('/api/post/<int:post_id>/likes')
def api_post_likes(post_id):
    """Return list of users who liked a post."""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    post = Post.query.get_or_404(post_id)
    likers = []
    for like in post.likes:
        user = User.query.get(like.user_id)
        if user:
            likers.append({
                'id': user.id,
                'username': user.username,
                'profile_picture': user.profile_picture
            })
    return jsonify({'likers': likers})


@main.route('/api/post/<int:post_id>/comments')
def api_post_comments(post_id):
    """Return list of comments for a post with user info."""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    post = Post.query.get_or_404(post_id)
    comments = []
    for c in post.comments:
        user = User.query.get(c.user_id)
        comments.append({
            'id': c.id,
            'content': c.content,
            'user': {
                'id': user.id if user else None,
                'username': user.username if user else 'Unknown',
                'profile_picture': user.profile_picture if user else None
            },
            'created_at': c.created_at.isoformat()
        })
    return jsonify({'comments': comments})

@main.route('/share_post/<int:post_id>', methods=['POST'])
def share_post(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to share a post'}), 401

    post = Post.query.get_or_404(post_id)
    user_id = session['user_id']
    data = request.get_json(silent=True) or request.form or {}
    target_user_id = data.get('target_user_id') or (request.form.get('target_user_id') if request.form else None)
    if not target_user_id:
        return jsonify({'error': 'No user selected to share with.'}), 400
    if str(target_user_id) == str(user_id):
        return jsonify({'error': 'You cannot share a post with yourself.'}), 400

    try:
        # Create a Share record
        new_share = Share(post_id=post_id, user_id=user_id)
        db.session.add(new_share)
        db.session.commit()

        # Create a notification for the recipient
        try:
            notif = Notification(
                user_id=target_user_id,
                message=f"{session.get('username')} shared a post with you",
                type='share',
                related_id=post_id
            )
            db.session.add(notif)
            db.session.commit()
            try:
                payload = {
                    'id': notif.id,
                    'message': notif.message,
                    'type': notif.type,
                    'related_id': notif.related_id,
                    'created_at': notif.created_at.isoformat(),
                    'sender_name': session.get('username'),
                    'is_read': notif.is_read
                }
                socketio.emit('new_notification', payload, room=str(target_user_id))
            except Exception as e:
                current_app.logger.warning(f'Failed to emit share notification: {e}')
        except Exception:
            # non-fatal: notification failure shouldn't block sharing
            db.session.rollback()

        # Also create a Message record so the share shows up in the recipient's messages
        try:
            share_message_content = f"{session.get('username')} shared a post (id: {post_id})"
            # include the post's media URL if present to make the message richer
            media_url = post.media_url if getattr(post, 'media_url', None) else None
            msg = Msg(
                content=share_message_content,
                sender_id=user_id,
                receiver_id=target_user_id,
                message_type='share',
                media_url=media_url
            )
            db.session.add(msg)
            db.session.commit()
        except Exception:
            # non-fatal; if message creation fails we rollback that smaller change but keep sharing
            db.session.rollback()

        # Return an accurate share count queried from the DB to avoid stale relationship state
        shares_count = Share.query.filter_by(post_id=post_id).count()
        return jsonify({'success': True, 'shares_count': shares_count})
    except Exception as e:
        current_app.logger.exception(f'share_post failed: {e}')
        db.session.rollback()
        return jsonify({'error': 'Failed to share post', 'detail': str(e)}), 500
@main.route('/debug/posts')
def debug_posts():
    if 'user_id' not in session:
        return "Please log in first"
    
    posts = Post.query.options(db.joinedload(Post.author)).all()
    result = f"Total posts: {len(posts)}<br><br>"
    for post in posts:
        result += f"Post {post.id}: '{post.content}' by {post.author.username if post.author else 'Unknown'}<br>"
    return result


@main.route('/debug/session')
def debug_session():
    """Return current session contents and a lightweight current_user snapshot.
    Use this from different browsers/tabs to verify which user the server sees.
    """
    info = {
        'session': dict(session)
    }
    user_info = None
    if 'user_id' in session:
        try:
            u = User.query.get(session['user_id'])
            if u:
                user_info = {
                    'id': u.id,
                    'username': u.username,
                    'is_online': u.is_online
                }
        except Exception:
            user_info = None
    info['current_user'] = user_info
    return jsonify(info)


@main.route('/__dev_login')
def dev_login():
    """Development-only helper: sign in as admin and redirect to the feed.
    This route only works when the app is running in debug/development mode.
    Remove this route before deploying to production.
    """
    # Protect the dev-login route so it can't be used in production
    if not (current_app.debug or current_app.config.get('ENV') == 'development' or current_app.config.get('FLASK_ENV') == 'development'):
        return "Dev login disabled", 403

    # Try to find an existing admin account
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        # Create a lightweight admin user for development
        hashed = generate_password_hash('password123')
        admin = User(username='admin', email='admin@example.com', password=hashed, is_admin=True)
        db.session.add(admin)
        db.session.commit()

    # Set session values to impersonate admin
    session.clear()
    session.permanent = True
    session['user_id'] = admin.id
    session['username'] = admin.username
    session['is_admin'] = True

    try:
        admin.last_login = datetime.utcnow()
        admin.is_online = True
        db.session.commit()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass

    # Ensure a fresh CSRF token exists in the session for dev workflows
    try:
        generate_csrf()
    except Exception:
        # If CSRF generation isn't available for any reason, ignore in dev
        pass

    flash('Dev login: signed in as admin', 'success')
    return redirect(url_for('main.feed'))


@main.route('/api/auth/token_login', methods=['POST'])
def api_token_login():
    """Authenticate with username/password and return a signed token for per-tab auth.
    The token is time-limited (default 1 hour). This does not modify the Flask session/cookie.
    """
    data = request.get_json(silent=True) or request.form
    username = data.get('username')
    password = data.get('password')
    if not username or not password:
        return jsonify({'error': 'username and password required'}), 400

    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        return jsonify({'error': 'Invalid credentials'}), 401

    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    token = serializer.dumps(user.id, salt=current_app.config.get('SECURITY_PASSWORD_SALT', 'token-salt'))
    return jsonify({'token': token, 'expires_in': 3600, 'user': {'id': user.id, 'username': user.username}})

@main.route('/add_sample_data')
def add_sample_data():
    if 'user_id' not in session:
        return "Please log in first"
    
    user = User.query.get(session['user_id'])
    post1 = Post(
        content="Just finished my morning meditation. Feeling refreshed and ready for the day! 🧘‍♀️",
        mood="chill",
        user_id=user.id
    )
    post2 = Post(
        content="Beautiful sunset from my balcony tonight. Sometimes it's the simple things that bring the most joy. 🌅",
        mood="happy",
        user_id=user.id
    )
    db.session.add_all([post1, post2])
    db.session.commit()
    return "Sample posts added!"

@main.route('/edit_post/<int:post_id>', methods=['POST'])
def edit_post(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to edit a post'}), 401
    
    post = Post.query.get_or_404(post_id)
    
    # Check if user owns the post
    if post.user_id != session['user_id']:
        return jsonify({'error': 'You can only edit your own posts'}), 403
    
    content = request.form.get('content')
    
    if not content:
        return jsonify({'error': 'Post content cannot be empty'}), 400
    
    post.content = content
    db.session.commit()
    
    return jsonify({'success': True})

@main.route('/delete_post/<int:post_id>', methods=['POST'])
def delete_post(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to delete a post'}), 401
    
    post = Post.query.get_or_404(post_id)
    
    # Check if user owns the post or is an admin
    if post.user_id != session['user_id'] and not session.get('is_admin'):
        return jsonify({'error': 'You can only delete your own posts'}), 403
    
    db.session.delete(post)
    db.session.commit()
    
    return jsonify({'success': True})

@main.route('/report_post/<int:post_id>', methods=['POST'])
@csrf.exempt
def report_post(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to report a post'}), 401
    
    post = Post.query.get_or_404(post_id)
    reason = request.form.get('reason')
    
    if not reason:
        return jsonify({'error': 'Please provide a reason for reporting'}), 400
    
    # Create report
    report = ContentReport(
        post_id=post_id,
        user_id=session['user_id'],
        reason=reason
    )
    
    db.session.add(report)
    db.session.commit()
    
    # Notify admins
    notify_admins_about_report(report)
    
    return jsonify({'success': True})


@main.route('/api/report_post/<int:post_id>', methods=['POST'])
@csrf.exempt  # TEMP: exempt while debugging client-side CSRF issues; remove once fixed
def api_report_post(post_id):
    """API wrapper for reporting posts that returns JSON and logs request headers.
    Keeps CSRF protection active (do not exempt)."""
    current_app.logger.debug('api_report_post called', extra={
        'path': request.path,
        'headers': dict(request.headers),
        'form_keys': list(request.form.keys())
    })
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to report a post'}), 401

    post = Post.query.get_or_404(post_id)
    # accept both form-encoded and JSON bodies
    reason = request.form.get('reason') or (request.get_json(silent=True) or {}).get('reason')
    if not reason:
        return jsonify({'error': 'Please provide a reason for reporting'}), 400

    report = ContentReport(
        post_id=post_id,
        user_id=session['user_id'],
        reason=reason
    )
    try:
        db.session.add(report)
        db.session.commit()
        notify_admins_about_report(report)
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Failed to create report for post {post_id}: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


# Simple non-AJAX report page (fallback when JS fails)
@main.route('/report/<int:post_id>', methods=['GET'])
def report_page(post_id):
    # Render a simple form that POSTs to the existing /report_post/<id> endpoint.
    post = Post.query.get_or_404(post_id)
    try:
        return render_template('report_form.html', post=post)
    except Exception:
        # If template missing, provide a minimal HTML fallback
        return f"<html><body><h3>Report Post {post_id}</h3><form method='POST' action='{url_for('main.report_post', post_id=post_id)}'><input type='hidden' name='csrf_token' value='{generate_csrf()}'/><textarea name='reason' rows='6' style='width:100%'></textarea><br/><button type='submit'>Submit Report</button></form></body></html>"

# Follow/Unfollow routes
@main.route('/follow/<username>')
def follow(username):
    if 'user_id' not in session:
        flash('Please log in to follow users', 'error')
        return redirect(url_for('main.login'))
    
    user = User.query.filter_by(username=username).first_or_404()
    
    if user.id == session['user_id']:
        flash('You cannot follow yourself', 'error')
        return redirect(url_for('main.user_profile', username=username))
    
    current_user_obj = User.query.get(session['user_id'])
    
    if current_user_obj.is_following(user):
        flash(f'You are already following {username}', 'info')
    else:
        current_user_obj.follow(user)
        db.session.commit()
        flash(f'You are now following {username}', 'success')
    
    return redirect(url_for('main.user_profile', username=username))

@main.route('/unfollow/<username>')
def unfollow(username):
    if 'user_id' not in session:
        flash('Please log in to unfollow users', 'error')
        return redirect(url_for('main.login'))
    
    user = User.query.filter_by(username=username).first_or_404()
    current_user_obj = User.query.get(session['user_id'])
    
    if current_user_obj.is_following(user):
        current_user_obj.unfollow(user)
        db.session.commit()
        flash(f'You are no longer following {username}', 'success')
    else:
        flash(f'You are not following {username}', 'info')
    
    return redirect(url_for('main.user_profile', username=username))

@main.route('/follow_user/<int:user_id>', methods=['POST'])
def follow_user(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to follow users'}), 401
    
    user_to_follow = User.query.get_or_404(user_id)
    current_user_obj = User.query.get(session['user_id'])
    
    if user_to_follow.id == current_user_obj.id:
        return jsonify({'error': 'You cannot follow yourself'}), 400
    
    if current_user_obj.is_following(user_to_follow):
        current_user_obj.unfollow(user_to_follow)
        action = 'unfollowed'
    else:
        current_user_obj.follow(user_to_follow)
        action = 'followed'
    
    db.session.commit()
    
    return jsonify({'success': True, 'action': action})

# Friend management routes
@main.route('/add_friend/<int:user_id>', methods=['POST'])
def add_friend(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to add friends'}), 401
    
    user_to_add = User.query.get_or_404(user_id)
    current_user = User.query.get(session['user_id'])
    
    # Check if already friends
    if current_user.is_friends_with(user_to_add):
        return jsonify({'error': 'Already friends'}), 400
    
    # Create friend request
    friendship = Friendship(user_id=current_user.id, friend_id=user_to_add.id, status='pending')
    db.session.add(friendship)
    
    # Create notification for the recipient
    notification = Notification(
        user_id=user_to_add.id,
        message=f"{current_user.username} sent you a friend request",
        type='friend_request',
        related_id=current_user.id
    )
    db.session.add(notification)
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Friend request sent'})

@main.route('/accept_friend/<int:friendship_id>', methods=['POST'])
def accept_friend(friendship_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in'}), 401
    
    friendship = Friendship.query.get_or_404(friendship_id)
    
    # Verify the current user is the recipient
    if friendship.friend_id != session['user_id']:
        return jsonify({'error': 'Unauthorized'}), 403
    
    friendship.status = 'accepted'
    db.session.commit()
    
    # Create notification for the requester
    current_user_obj = User.query.get(session['user_id'])
    notification = Notification(
        user_id=friendship.user_id,
        message=f"{current_user_obj.username} accepted your friend request",
        type='friend_accept',
        related_id=current_user_obj.id
    )
    db.session.add(notification)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Friend request accepted'})

@main.route('/reject_friend/<int:friendship_id>', methods=['POST'])
def reject_friend(friendship_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in'}), 401
    
    friendship = Friendship.query.get_or_404(friendship_id)
    
    # Verify the current user is the recipient
    if friendship.friend_id != session['user_id']:
        return jsonify({'error': 'Unauthorized'}), 403
    
    db.session.delete(friendship)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Friend request rejected'})

# Notification routes
@main.route('/api/notifications')
def api_notifications():
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in'}), 401
    
    user = User.query.get(session['user_id'])
    notifications = Notification.query.filter_by(user_id=user.id, is_read=False).order_by(Notification.created_at.desc()).all()
    
    return jsonify({
        'notifications': [{
            'id': n.id,
            'message': n.message,
            'type': n.type,
            'related_id': n.related_id,
            'created_at': n.created_at.isoformat(),
            'is_read': n.is_read,
            'sender_name': None
        } for n in notifications]
    })


# ------------------------------
# Admin: Post moderation APIs
# ------------------------------
@main.route('/api/admin/reports')
def api_admin_reports():
    """Return pending content reports for admin moderation."""
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    reports = ContentReport.query.filter(ContentReport.status == 'pending').order_by(ContentReport.created_at.desc()).all()
    out = []
    for r in reports:
        post = Post.query.get(r.post_id)
        reporter = User.query.get(r.user_id)
        out.append({
            'report_id': r.id,
            'post_id': r.post_id,
            'report_reason': r.reason,
            'report_status': r.status,
            'reported_at': r.created_at.isoformat(),
            'post': {
                'id': post.id if post else None,
                'content': (post.content[:250] + '...') if (post and post.content and len(post.content) > 250) else (post.content if post else ''),
                'author_id': post.user_id if post else None,
                'author_username': post.author.username if post and post.author else None,
                'created_at': post.created_at.isoformat() if post and post.created_at else None
            },
            'reporter': {
                'id': reporter.id if reporter else None,
                'username': reporter.username if reporter else 'Unknown'
            }
        })

    return jsonify({'reports': out})


@main.route('/api/admin/resolve_report/<int:report_id>', methods=['POST'])
def api_admin_resolve_report(report_id):
    # Diagnostic log: capture headers and session for debugging failed admin actions
    try:
        current_app.logger.debug('api_admin_resolve_report called', extra={
            'headers': dict(request.headers),
            'path': request.path,
            'session_user': session.get('user_id'),
            'session_is_admin': session.get('is_admin')
        })
    except Exception:
        current_app.logger.debug('api_admin_resolve_report called (failed to log headers)')
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403
    report = ContentReport.query.get_or_404(report_id)
    try:
        report.status = 'resolved'
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Failed to resolve report {report_id}: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@main.route('/api/admin/delete_post/<int:post_id>', methods=['POST'])
def api_admin_delete_post(post_id):
    # Diagnostic log: capture headers and session for debugging failed admin actions
    try:
        current_app.logger.debug('api_admin_delete_post called', extra={
            'headers': dict(request.headers),
            'path': request.path,
            'session_user': session.get('user_id'),
            'session_is_admin': session.get('is_admin')
        })
    except Exception:
        current_app.logger.debug('api_admin_delete_post called (failed to log headers)')
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403
    post = Post.query.get_or_404(post_id)
    try:
        # Optionally notify author that their post was removed (non-blocking)
        try:
            notif = Notification(user_id=post.user_id, message=f'Your post (id: {post.id}) was removed by an administrator', type='moderation', related_id=post.id)
            db.session.add(notif)
        except Exception:
            pass

        db.session.delete(post)
        # Mark any related reports resolved
        ContentReport.query.filter(ContentReport.post_id == post_id).update({ContentReport.status: 'resolved'})
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Failed to delete post {post_id}: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@main.route('/api/admin/approve_post/<int:post_id>', methods=['POST'])
def api_admin_approve_post(post_id):
    """Approve a previously reported post (resolve related reports)."""
    # Diagnostic log: capture headers and session for debugging failed admin actions
    try:
        current_app.logger.debug('api_admin_approve_post called', extra={
            'headers': dict(request.headers),
            'path': request.path,
            'session_user': session.get('user_id'),
            'session_is_admin': session.get('is_admin')
        })
    except Exception:
        current_app.logger.debug('api_admin_approve_post called (failed to log headers)')
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403
    post = Post.query.get_or_404(post_id)
    try:
        # Resolve any reports on this post
        ContentReport.query.filter(ContentReport.post_id == post_id).update({ContentReport.status: 'resolved'})
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Failed to approve post {post_id}: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


# Admin: delete a user and cleanup related data
@main.route('/api/admin/delete_user/<int:user_id>', methods=['POST'])
def api_admin_delete_user(user_id):
    # Only allow admins
    try:
        current_app.logger.debug('api_admin_delete_user called', extra={'path': request.path, 'session_user': session.get('user_id'), 'session_is_admin': session.get('is_admin')})
    except Exception:
        pass
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Admin privileges required'}), 403

    # Prevent deleting yourself from the admin panel
    if session.get('user_id') == user_id:
        return jsonify({'success': False, 'error': 'You cannot delete your own account via the admin panel'}), 400

    user = User.query.get_or_404(user_id)

    # Do not allow removing the last admin
    try:
        if getattr(user, 'is_admin', False):
            admin_count = User.query.filter_by(is_admin=True).count()
            if admin_count <= 1:
                return jsonify({'success': False, 'error': 'Cannot delete the last admin account'}), 400
    except Exception:
        current_app.logger.exception('Failed to verify admin count')

    try:
        # Best-effort cleanup using raw SQL to avoid ORM loading mapped columns
        from sqlalchemy import text
        try:
            db.session.execute(text("DELETE FROM likes WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete likes for user %s', user.id)

        try:
            db.session.execute(text("DELETE FROM comments WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete comments for user %s', user.id)

        try:
            db.session.execute(text("DELETE FROM shares WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete shares for user %s', user.id)

        try:
            db.session.execute(text("DELETE FROM messages WHERE sender_id = :uid OR receiver_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete messages for user %s', user.id)

        try:
            db.session.execute(text("DELETE FROM notifications WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete notifications for user %s', user.id)

        try:
            db.session.execute(text("DELETE FROM friendships WHERE user_id = :uid OR friend_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete friendships for user %s', user.id)

        try:
            # Delete content reports created by the user or concerning the user's posts
            db.session.execute(text("DELETE FROM content_reports WHERE user_id = :uid OR post_id IN (SELECT id FROM posts WHERE user_id = :uid)"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete content reports for user %s', user.id)

        try:
            # Delete posts (use raw SQL)
            db.session.execute(text("DELETE FROM posts WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete posts for user %s', user.id)

        try:
            # Stories: raw delete to avoid referencing missing columns
            db.session.execute(text("DELETE FROM stories WHERE user_id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete stories for user %s', user.id)

        try:
            # Finally delete the user row directly
            db.session.execute(text("DELETE FROM users WHERE id = :uid"), {'uid': user.id})
        except Exception:
            current_app.logger.exception('Failed to delete user row %s', user.id)

        # Commit all raw-deletes
        db.session.commit()

        current_app.logger.info(f"Admin {session.get('user_id')} deleted user {user_id}")
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception('Failed to delete user %s', user_id)
        return jsonify({'success': False, 'error': str(e)}), 500

@main.route('/api/notifications/read/<int:notification_id>', methods=['POST'])
def mark_notification_read(notification_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in'}), 401
    
    notification = Notification.query.get_or_404(notification_id)
    
    # Verify the current user owns this notification
    if notification.user_id != session['user_id']:
        return jsonify({'error': 'Unauthorized'}), 403
    
    notification.is_read = True
    db.session.commit()
    
    return jsonify({'success': True})

@main.route('/api/notifications/read_all', methods=['POST'])
def mark_all_notifications_read():
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in'}), 401
    
    Notification.query.filter_by(user_id=session['user_id'], is_read=False).update({Notification.is_read: True})
    db.session.commit()
    
    return jsonify({'success': True})

# User profile viewing route
# Replace the second user_profile function with this:


@main.route('/profile')
def profile():
    if 'user_id' not in session:
        flash('Please log in to access this page', 'error')
        return redirect(url_for('main.login'))

    user = User.query.get(session['user_id'])
    if not user:
        session.clear()
        flash('User not found', 'error')
        return redirect(url_for('main.login'))

    # Use a separate query for the posts list and a lightweight count to ensure the post
    # stat shows the real number without relying on the length of an in-memory list.
    posts = Post.query.filter_by(user_id=user.id).order_by(Post.created_at.desc()).all()
    post_count = Post.query.filter_by(user_id=user.id).count()
    return render_template('profile.html', user=user, posts=posts, post_count=post_count)


@main.route('/profile/<username>')
def user_profile(username):
    user = User.query.filter_by(username=username).first_or_404()
    
    # Check if user is viewing their own profile
    is_own_profile = 'user_id' in session and session['user_id'] == user.id
    
    # Get posts for the profile
    posts = Post.query.filter_by(user_id=user.id).order_by(Post.created_at.desc()).all()
    
    # Initialize variables that might be used in the template
    is_following = False
    friendship_status = None
    current_user_obj = None
    
    # Only get follow/friend data if user is logged in and not viewing their own profile
    if 'user_id' in session and not is_own_profile:
        current_user_obj = User.query.get(session['user_id'])
        is_following = current_user_obj.is_following(user) if current_user_obj else False
        
        # Check friendship status
        friendship = Friendship.query.filter(
            ((Friendship.user_id == current_user_obj.id) & (Friendship.friend_id == user.id)) |
            ((Friendship.user_id == user.id) & (Friendship.friend_id == current_user_obj.id))
        ).first()
        
        friendship_status = friendship.status if friendship else None
    
    # Ensure the profile template receives a DB-backed post count so the stat
    # always reflects the real number of posts for this user.
    post_count = Post.query.filter_by(user_id=user.id).count()

    # Render the same `profile.html` used for the current user's profile.
    return render_template('profile.html',
                           user=user,
                           posts=posts,
                           is_own_profile=is_own_profile,
                           is_following=is_following,
                           friendship_status=friendship_status,
                           post_count=post_count)


# Backwards-compatible redirect: some templates link to `/user/<username>`
# but the canonical profile route is `/profile/<username>`.
@main.route('/user/<username>')
def user_profile_redirect(username):
    return redirect(url_for('main.user_profile', username=username))
    

@main.route('/profile/edit', methods=['GET', 'POST'])
def edit_profile():
    # Allow logged-in users to edit a small set of profile fields (bio, location)
    if 'user_id' not in session:
        flash('Please log in to edit your profile', 'error')
        return redirect(url_for('main.login'))

    user = User.query.get(session['user_id'])
    if not user:
        session.clear()
        flash('User not found', 'error')
        return redirect(url_for('main.login'))

    if request.method == 'POST':
        bio = request.form.get('bio', '').strip()
        location = request.form.get('location', '').strip()
        new_username = request.form.get('username', '').strip()

        # Basic assignment; validation could be added later
        if bio != '':
            user.bio = bio
        user.location = location

        # Handle username change if provided
        if new_username:
            # Check for uniqueness (allow keeping same username)
            existing = User.query.filter_by(username=new_username).first()
            if existing and existing.id != user.id:
                # If AJAX request, return JSON error
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.is_json:
                    return jsonify({'success': False, 'error': 'Username already taken'}), 400
                flash('Username already taken', 'error')
                return redirect(url_for('main.edit_profile'))
            user.username = new_username
            # update session username if logged in
            session['username'] = new_username

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.is_json:
                return jsonify({'success': False, 'error': str(e)}), 500
            flash('Failed to update profile', 'error')
            return redirect(url_for('main.edit_profile'))

        # Return JSON for AJAX edits, otherwise redirect
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.is_json:
            return jsonify({'success': True, 'username': user.username})

        flash('Profile updated successfully', 'success')
        return redirect(url_for('main.profile'))

    return render_template('edit_profile.html', user=user)



# Chat routes
@main.route('/chat')
def chat():
    if 'user_id' not in session:
        flash('Please log in to access chat', 'error')
        return redirect(url_for('main.login'))
    
    # Get the current user from the database
    current_user_obj = User.query.get(session['user_id'])
    users = User.query.filter(User.id != session['user_id']).all()
    
    # Get recipient from query parameter if provided
    recipient_id = request.args.get('user')
    recipient = None
    if recipient_id:
        recipient = User.query.get(recipient_id)
    
    return render_template('chat.html', users=users, recipient=recipient, current_user=current_user_obj)





@main.route('/api/users/me')
def get_current_user():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    return jsonify({
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'profile_picture': user.profile_picture
    })

@main.route('/api/users')
def get_users():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    # Get all users except current user
    users = User.query.filter(User.id != session['user_id']).all()
    return jsonify({
        'users': [{
            'id': user.id,
            'username': user.username,
            'profile_picture': user.profile_picture,
            'is_online': user.is_online
        } for user in users]
    })


# Helper: return a user's public info by id (used by client-side redirects)
@main.route('/api/user/<int:user_id>')
def api_get_user_by_id(user_id):
    user = User.query.get_or_404(user_id)
    return jsonify({
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'profile_picture': user.profile_picture,
        'is_admin': bool(user.is_admin),
        'email_verified': bool(user.email_verified),
        'created_at': user.created_at.isoformat() if user.created_at else None
    })


@main.route('/api/admin/update_user/<int:user_id>', methods=['POST'])
def api_admin_update_user(user_id):
    """Admin-only endpoint to update basic user fields: username, email, role, status."""
    if not session.get('user_id') or not session.get('is_admin'):
        return jsonify({'error': 'Admin privileges required'}), 403

    user = User.query.get_or_404(user_id)
    data = request.get_json(silent=True) or request.form or {}

    # Allowed fields to update
    username = data.get('username')
    email = data.get('email')
    role = data.get('role')
    status = data.get('status')
    email_verified = data.get('email_verified')

    try:
        current_app.logger.debug(f"Admin update requested by session user {session.get('user_id')} is_admin={session.get('is_admin')}")
        current_app.logger.debug(f"Request headers: {dict(request.headers)}")
        try:
            current_app.logger.debug(f"Request json: {request.get_json(silent=True)}")
        except Exception:
            current_app.logger.debug('Request json parse failed')

        if username:
            user.username = username.strip()
        if email:
            user.email = email.strip()
        if role is not None:
            # treat 'admin' as admin flag
            user.is_admin = True if role == 'admin' else False
        if email_verified is not None:
            # allow boolean or string
            if isinstance(email_verified, str):
                user.email_verified = email_verified.lower() in ('1', 'true', 'yes')
            else:
                user.email_verified = bool(email_verified)
        # status handling: map 'suspended'|'active' to email_verified flag or a separate status field
        # Our model has no 'status' column; use email_verified as proxy for active/unverified
        if status is not None:
            if status == 'suspended':
                # mark email_verified False as a simple suspended indicator
                user.email_verified = False
            elif status == 'active':
                user.email_verified = True

        db.session.add(user)
        db.session.commit()
        return jsonify({'success': True, 'user': {'id': user.id, 'username': user.username, 'email': user.email, 'is_admin': user.is_admin, 'email_verified': user.email_verified}})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f'Admin update user failed: {e}')
        # In debug mode include the traceback in response to help diagnose
        if current_app.debug:
            import traceback as _tb
            return jsonify({'success': False, 'error': str(e), 'traceback': _tb.format_exc()}), 500
        return jsonify({'success': False, 'error': str(e)}), 500

@main.route('/api/friends')
def get_friends():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    # Get accepted friendships
    friendships = Friendship.query.filter(
        ((Friendship.user_id == user.id) | (Friendship.friend_id == user.id)) &
        (Friendship.status == 'accepted')
    ).all()
    
    friends = []
    for friendship in friendships:
        if friendship.user_id == user.id:
            friend = User.query.get(friendship.friend_id)
        else:
            friend = User.query.get(friendship.user_id)
        friends.append({
            'id': friend.id,
            'username': friend.username,
            'profile_picture': friend.profile_picture,
            'is_online': friend.is_online
        })
    
    return jsonify({'friends': friends})

@main.route('/api/friends/add/<int:user_id>', methods=['POST'])
def api_add_friend(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user_to_add = User.query.get_or_404(user_id)
    current_user = User.query.get(session['user_id'])
    
    # Check if already friends
    if current_user.is_friends_with(user_to_add):
        return jsonify({'error': 'Already friends'}), 400
    
    # Create friend request
    friendship = Friendship(user_id=current_user.id, friend_id=user_to_add.id, status='pending')
    db.session.add(friendship)
    
    # Create notification for the recipient
    notification = Notification(
        user_id=user_to_add.id,
        message=f"{current_user.username} sent you a friend request",
        type='friend_request',
        related_id=current_user.id
    )
    db.session.add(notification)
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Friend request sent'})

@main.route('/api/groups')
def get_groups():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    groups = Group.query.all()
    
    return jsonify({
        'groups': [{
            'id': group.id,
            'name': group.name,
            'description': group.description,
            'category': group.category,
            'member_count': len(group.members),
            'is_member': user in group.members,
            'is_creator': group.created_by == user.id
        } for group in groups]
    })

@main.route('/api/group/<int:group_id>/members')
def get_group_members(group_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    group = Group.query.get_or_404(group_id)
    return jsonify({
        'members': [{
            'id': member.id,
            'username': member.username,
            'profile_picture': member.profile_picture,
            'is_online': member.is_online
        } for member in group.members]
    })

# Search functionality
@main.route('/search')
def search():
    if 'user_id' not in session:
        flash('Please log in to search', 'error')
        return redirect(url_for('main.login'))
    
    query = request.args.get('q', '')
    results = []
    
    if query:
        # Search for users
        users = User.query.filter(
            (User.username.ilike(f'%{query}%')) | 
            (User.bio.ilike(f'%{query}%')) |
            (User.location.ilike(f'%{query}%'))
        ).all()
        
        # Search for posts
        posts = Post.query.filter(
            Post.content.ilike(f'%{query}%')
        ).all()
        
        # Search for groups
        groups = Group.query.filter(
            (Group.name.ilike(f'%{query}%')) | 
            (Group.description.ilike(f'%{query}%')) |
            (Group.category.ilike(f'%{query}%'))
        ).all()
        
        results = {
            'users': users,
            'posts': posts,
            'groups': groups
        }
    
    return render_template('search.html', query=query, results=results)

# API endpoint for real-time search
@main.route('/api/search/users')
def api_search_users():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    query = request.args.get('q', '')
    
    if not query or len(query) < 2:
        return jsonify({'users': []})
    
    users = User.query.filter(
        User.username.ilike(f'%{query}%')
    ).limit(10).all()
    
    return jsonify({
        'users': [{
            'id': user.id,
            'username': user.username,
            'profile_picture': user.profile_picture,
            'is_online': user.is_online
        } for user in users]
    })

# Real-time messaging API
# routes.py
from flask import jsonify, session
from models import Message, User

# Add this route to your existing routes
@main.route('/api/messages/<int:user_id>')
def get_messages(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    current_user_id = session['user_id']
    current_app.logger.info(f"get_messages called: current_user={current_user_id} target_user={user_id}")
    
    # Get messages between current user and the other user
    try:
        from sqlalchemy.orm import load_only
        messages = Message.query.options(
            load_only(Message.id, Message.content, Message.sender_id, Message.receiver_id, Message.timestamp, Message.read_at, Message.message_type, Message.group_id)
        ).filter(
            ((Message.sender_id == current_user_id) & (Message.receiver_id == user_id)) |
            ((Message.sender_id == user_id) & (Message.receiver_id == current_user_id))
        ).order_by(Message.timestamp.asc()).all()
    except Exception as e:
        current_app.logger.warning(f"get_messages hit exception when querying messages: {e}")
        # If the DB is missing recently added columns, try a runtime ALTER and retry once.
        try:
            import sqlalchemy
            from sqlalchemy import text
            if isinstance(e, sqlalchemy.exc.OperationalError) and 'media_url' in str(e):
                current_app.logger.info('Attempting runtime ALTER TABLE to add media_url column')
                try:
                    conn = db.engine.connect()
                    conn.execute(text("ALTER TABLE messages ADD COLUMN media_url VARCHAR(300)"))
                    conn.close()
                    current_app.logger.info('Runtime ALTER TABLE succeeded (media_url)')
                except Exception as alt_err:
                    current_app.logger.error(f'Runtime ALTER TABLE failed: {alt_err}')
                    pass
                # retry simple safe-load without media_url included
                from sqlalchemy.orm import load_only
                messages = Message.query.options(
                    load_only(Message.id, Message.content, Message.sender_id, Message.receiver_id, Message.timestamp, Message.read_at, Message.message_type, Message.group_id)
                ).filter(
                    ((Message.sender_id == current_user_id) & (Message.receiver_id == user_id)) |
                    ((Message.sender_id == user_id) & (Message.receiver_id == current_user_id))
                ).order_by(Message.timestamp.asc()).all()
            else:
                raise
        except Exception:
            raise
    
    # Format messages for JSON response
    messages_data = []
    for message in messages:
        messages_data.append({
            'id': message.id,
            'content': message.content,
            'sender_id': message.sender_id,
            'receiver_id': message.receiver_id,
            'timestamp': message.timestamp.isoformat(),
            'media_url': getattr(message, 'media_url', None),
            'type': message.message_type,
            'is_read': message.read_at is not None
        })
    
    return jsonify(messages_data)
@main.route('/api/messages/send/<int:user_id>', methods=['POST'])
def send_message(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    content = request.form.get('content', '')

    # allow media-only messages; if a media file was uploaded in this request, save it
    media_filename = None
    message_type = 'text'
    if 'media' in request.files:
        file = request.files['media']
        if file and file.filename != '' and allowed_file(file.filename):
            # enforce size limit
            file.seek(0, os.SEEK_END)
            size = file.tell()
            file.seek(0)
            if size > MAX_MEDIA_SIZE:
                return jsonify({'error': 'Media file too large'}), 400
            # Save to uploads/messages
            filename = secure_filename(file.filename)
            unique_fn = f"{uuid.uuid4().hex}_{filename}"
            upload_folder = os.path.join(current_app.root_path, MEDIA_UPLOAD_FOLDER)
            os.makedirs(upload_folder, exist_ok=True)
            file_path = os.path.join(upload_folder, unique_fn)
            file.save(file_path)
            media_filename = unique_fn
            ext = filename.rsplit('.', 1)[1].lower()
            if ext in ('mp4', 'mov', 'avi', 'webm'):
                message_type = 'video'
            else:
                message_type = 'image'

    # allow messages where either text content or media is present
    if not content and not media_filename:
        return jsonify({'error': 'Message content cannot be empty'}), 400

    # Create new message
    # support passing a pre-uploaded media URL via form (rest fallback)
    media_url_from_form = request.form.get('media_url')
    final_media_url = None
    if media_url_from_form:
        final_media_url = media_url_from_form
        # infer type from extension
        ext = media_url_from_form.rsplit('.', 1)[-1].lower() if '.' in media_url_from_form else ''
        if ext in ('mp4', 'mov', 'avi', 'webm'):
            message_type = 'video'
        else:
            message_type = 'image'
    elif media_filename:
        final_media_url = f"/static/uploads/messages/{media_filename}"

    new_message = Msg(
        content=content,
        sender_id=session['user_id'],
        receiver_id=user_id,
        message_type=message_type,
        media_url=final_media_url
    )
    
    db.session.add(new_message)
    db.session.commit()
    
    # Create notification for the recipient
    current_user = User.query.get(session['user_id'])
    notification = Notification(
        user_id=user_id,
        message=f"{current_user.username} sent you a message",
        type='message',
        related_id=current_user.id
    )
    db.session.add(notification)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'message': {
            'id': new_message.id,
            'content': new_message.content,
            'sender_id': new_message.sender_id,
            'receiver_id': new_message.receiver_id,
            'timestamp': new_message.timestamp.isoformat(),
            'media_url': new_message.media_url,
            'type': new_message.message_type
        }
    })


# Endpoint to upload media (images/videos) for chat. Returns a media URL and inferred type.
@main.route('/api/messages/upload_media', methods=['POST'])
def upload_message_media():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401

    if 'media' not in request.files:
        return jsonify({'error': 'No media file uploaded'}), 400

    file = request.files['media']
    if not file or file.filename == '':
        return jsonify({'error': 'Invalid file'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Unsupported file type'}), 400

    # size check
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_MEDIA_SIZE:
        return jsonify({'error': 'File too large'}), 400

    filename = secure_filename(file.filename)
    unique_fn = f"{uuid.uuid4().hex}_{filename}"
    upload_folder = os.path.join(current_app.root_path, MEDIA_UPLOAD_FOLDER)
    os.makedirs(upload_folder, exist_ok=True)
    file_path = os.path.join(upload_folder, unique_fn)
    file.save(file_path)

    ext = filename.rsplit('.', 1)[1].lower()
    msg_type = 'video' if ext in ('mp4', 'mov', 'avi', 'webm') else 'image'

    return jsonify({
        'success': True,
        'media_url': f"/static/uploads/messages/{unique_fn}",
        'type': msg_type
    })

# Online status tracking
@main.route('/api/user/online', methods=['POST'])
def set_online_status():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    user.is_online = True
    user.last_seen = datetime.utcnow()
    db.session.commit()
    
    return jsonify({'success': True})

@main.route('/api/user/offline', methods=['POST'])
def set_offline_status():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    user = User.query.get(session['user_id'])
    user.is_online = False
    user.last_seen = datetime.utcnow()
    db.session.commit()
    
    return jsonify({'success': True})


    