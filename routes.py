# ...existing code...
from flask import Blueprint
# Create the Blueprint first
main = Blueprint('main', __name__, template_folder='../templates')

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
from flask import Blueprint
from flask_wtf.csrf import generate_csrf, CSRFError
from flask import render_template, request, redirect, url_for, session, flash, jsonify, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from itsdangerous import URLSafeTimedSerializer
from werkzeug.utils import secure_filename
from flask_mail import Message
from models import User, Post, Group, Message as Msg, Like, Comment, Share, SubscriptionPlan, UserSubscription, AdCampaign, ContentReport, Friendship, Notification
from extensions import db, mail, cache
import os
import uuid
from flask_login import current_user, login_required







# Constants
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'mov', 'avi'}

# Add these constants near the top of your routes.py file, after the ALLOWED_EXTENSIONS definition
AVATAR_UPLOAD_FOLDER = os.path.join('static', 'uploads', 'avatars')
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5MB

# Create the Blueprint first
main = Blueprint('main', __name__, template_folder='../templates')

# ------------------------------


# ... (rest of your utility functions)

# ------------------------------
# ROUTES
# ------------------------------

@main.route('/update_avatar', methods=['POST'])
@login_required
def update_avatar():
    try:
        print("DEBUG: Update avatar route called")  # Debug message
        print(f"DEBUG: Request form data: {request.form}")  # Debug form data
        print(f"DEBUG: Request files: {request.files}")  # Debug files
        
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
                unique_filename = f"{current_user.id}_{int(datetime.now().timestamp())}_{filename}"
                upload_folder = os.path.join(current_app.root_path, AVATAR_UPLOAD_FOLDER)
                
                print(f"DEBUG: Upload folder: {upload_folder}")  # Debug upload folder
                
                # Ensure the upload directory exists
                os.makedirs(upload_folder, exist_ok=True)
                
                file_path = os.path.join(upload_folder, unique_filename)
                print(f"DEBUG: File path: {file_path}")  # Debug file path
                
                # Save the file
                file.save(file_path)
                print("DEBUG: File saved successfully")  # Debug message
                
                # Update user record
                current_user.profile_picture = unique_filename
                db.session.commit()
                print("DEBUG: Database updated successfully")  # Debug message
                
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
            current_user.profile_picture = f"color:{avatar_color}"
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
        traceback.print_exc()  # Print full traceback
        current_app.logger.error(f"Error updating avatar: {str(e)}")
        return jsonify({'success': False, 'error': 'An error occurred while updating your avatar.'})

# ------------------------------
# Utility functions
# ------------------------------
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_image(file):
    if file and allowed_file(file.filename):
        filename = str(uuid.uuid4()) + '.' + file.filename.rsplit('.', 1)[1].lower()
        filepath = os.path.join(current_app.config.get('UPLOAD_FOLDER', ''), 'images', filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        file.save(filepath)
        return filename
    return None

def send_password_reset_email(user):
    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    token = serializer.dumps(user.email, salt=current_app.config['SECURITY_PASSWORD_SALT'])
    reset_url = url_for('main.reset_password', token=token, _external=True)
    html = render_template('email/reset_password.html', reset_url=reset_url)
    subject = "Password Reset Request"
    msg = Message(subject, recipients=[user.email], html=html, sender=current_app.config.get('MAIL_DEFAULT_SENDER'))
    mail.send(msg)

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

@main.route('/create_group', methods=['POST'])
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
        new_group.members.append(user)
        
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

@main.route('/join_group/<int:group_id>', methods=['POST'])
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

@main.route('/leave_group/<int:group_id>', methods=['POST'])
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
            'author_username': post.author.username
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



@main.context_processor
def inject_csrf_token():
    return dict(csrf_token=generate_csrf)

@main.app_errorhandler(CSRFError)
def handle_csrf_error(e):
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
    
    return render_template('admin_dashboard.html', 
                         users_count=users_count,
                         posts_count=posts_count,
                         groups_count=groups_count,
                         reports_count=reports_count)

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
        email = request.form['email']
        user = User.query.filter_by(email=email).first()

        if user:
            send_password_reset_email(user)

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
        password = request.form['password']
        hashed_password = generate_password_hash(password)
        user.password = hashed_password
        db.session.commit()

        flash('Your password has been updated!', 'success')
        return redirect(url_for('main.login'))

    return render_template('reset_password.html', token=token)

@main.route('/feed')
def feed():
    if 'user_id' not in session:
        flash('Please log in to access this page', 'error')
        return redirect(url_for('main.login'))

    user = User.query.get(session['user_id'])
    if not user:
        session.clear()
        flash('User not found', 'error')
        return redirect(url_for('main.login'))

    # Get posts from users that the current user follows
    following_ids = [f.id for f in user.following] + [user.id]
    posts = Post.query.options(db.joinedload(Post.author)).filter(
        (Post.publish_at <= datetime.utcnow()) | (Post.publish_at.is_(None)),
        Post.user_id.in_(following_ids)
    ).order_by(Post.created_at.desc()).all()
    
    return render_template('feed.html', posts=posts, user=user)

@main.route('/create_post', methods=['POST'])
def create_post():
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to create a post'}), 401

    content = request.form.get('content')
    mood = request.form.get('mood', '')

    if not content:
        return jsonify({'error': 'Post content cannot be empty'}), 400

    media_filename = None
    if 'media' in request.files:
        file = request.files['media']
        if file and allowed_file(file.filename):
            media_filename = save_image(file)

    # Create Post object
    new_post = Post(
        content=content,
        mood=mood,
        user_id=session['user_id'],
        media_url=media_filename
    )

    db.session.add(new_post)
    db.session.commit()

    # Prepare post data to return
    post_data = {
        'id': new_post.id,
        'content': new_post.content,
        'media_url': new_post.media_url,
        'mood': new_post.mood,
        'created_at': new_post.created_at.strftime('%Y-%m-%d %H:%M:%S')
    }

    return jsonify({
        'success': True,
        'message': 'Post created successfully!',
        'post': post_data
    })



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

        db.session.add(new_group)
        db.session.commit()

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
    recent_conversations = Message.query.filter(
        (Message.sender_id == user_id) | (Message.receiver_id == user_id)
    ).order_by(Message.timestamp.desc()).all()
    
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
    
    return render_template('messages.html', chat_users=list(chat_users.values()))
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

    return jsonify({
        'success': True,
        'comment': {
            'content': new_comment.content,
            'username': new_comment.user.username,
            'created_at': new_comment.created_at.strftime('%B %d, %Y at %I:%M %p')
        }
    })

@main.route('/share_post/<int:post_id>', methods=['POST'])
def share_post(post_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please log in to share a post'}), 401
        
    post = Post.query.get_or_404(post_id)
    user_id = session['user_id']
    data = request.get_json(silent=True) or {}
    target_user_id = data.get('target_user_id')
    if not target_user_id:
        return jsonify({'error': 'No user selected to share with.'}), 400
    if str(target_user_id) == str(user_id):
        return jsonify({'error': 'You cannot share a post with yourself.'}), 400

    existing_share = Share.query.filter_by(user_id=user_id, post_id=post_id).first()
    if existing_share:
        return jsonify({'error': 'You have already shared this post'}), 400
    # Optionally, check if already shared with this user

    new_share = Share(user_id=user_id, post_id=post_id)
    db.session.add(new_share)

    shared_post = Post(
        content=f"Shared: {post.content}",
        user_id=target_user_id,
        original_post_id=post_id
    )
    db.session.add(shared_post)

    db.session.commit()

    # Create notification for target user
    target_user = User.query.get(target_user_id)
    if target_user:
        notification = Notification(
            user_id=target_user.id,
            message=f"{session.get('username')} shared a post with you",
            type='share',
            related_id=post_id
        )
        db.session.add(notification)
        db.session.commit()

    return jsonify({'success': True, 'shares_count': len(post.shares)})

# ------------------------------
# DEBUG / SAMPLE DATA ROUTES
# ------------------------------

@main.route('/debug/posts')
def debug_posts():
    if 'user_id' not in session:
        return "Please log in first"
    
    posts = Post.query.options(db.joinedload(Post.author)).all()
    result = f"Total posts: {len(posts)}<br><br>"
    for post in posts:
        result += f"Post {post.id}: '{post.content}' by {post.author.username if post.author else 'Unknown'}<br>"
    return result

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
            'created_at': n.created_at.isoformat()
        } for n in notifications]
    })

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

    posts = Post.query.filter_by(user_id=user.id).order_by(Post.created_at.desc()).all()
    return render_template('profile.html', user=user, posts=posts)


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
    
    return render_template('user_profile.html', 
                         user=user, 
                         posts=posts, 
                         is_following=is_following,
                         friendship_status=friendship_status,
                         current_user=current_user_obj,
                         is_own_profile=is_own_profile)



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
    
    # Get messages between current user and the other user
    messages = Message.query.filter(
        ((Message.sender_id == current_user_id) & (Message.receiver_id == user_id)) |
        ((Message.sender_id == user_id) & (Message.receiver_id == current_user_id))
    ).order_by(Message.timestamp.asc()).all()
    
    # Format messages for JSON response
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
    
    return jsonify(messages_data)
@main.route('/api/messages/send/<int:user_id>', methods=['POST'])
def send_message(user_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    content = request.form.get('content')
    
    if not content:
        return jsonify({'error': 'Message content cannot be empty'}), 400
    
    # Create new message
    new_message = Msg(
        content=content,
        sender_id=session['user_id'],
        receiver_id=user_id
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
            'timestamp': new_message.timestamp.isoformat()
        }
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


    