


# models.py
from extensions import db
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

# ------------------------------
# Association tables
# ------------------------------
followers = db.Table(
    'followers',
    db.Column('follower_id', db.Integer, db.ForeignKey('users.id')),
    db.Column('followed_id', db.Integer, db.ForeignKey('users.id'))
)

group_members = db.Table(
    'group_members',
    db.Column('user_id', db.Integer, db.ForeignKey('users.id')),
    db.Column('group_id', db.Integer, db.ForeignKey('groups.id'))
)

# ------------------------------
# User model
# ------------------------------
class User(db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    bio = db.Column(db.Text, nullable=True)
    location = db.Column(db.String(100), nullable=True)
    profile_picture = db.Column(db.String(200), nullable=True)
    
    is_online = db.Column(db.Boolean, default=False)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, default=datetime.utcnow)
    email_verified = db.Column(db.Boolean, default=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    posts = db.relationship('Post', backref='author', lazy=True, foreign_keys='Post.user_id')
    likes = db.relationship('Like', backref='user', lazy=True)
    comments = db.relationship('Comment', backref='user', lazy=True)
    shares = db.relationship('Share', backref='user', lazy=True)
    messages_sent = db.relationship('Message', foreign_keys='Message.sender_id', backref='sender', lazy=True)
    messages_received = db.relationship('Message', foreign_keys='Message.receiver_id', backref='receiver', lazy=True)
    notifications = db.relationship('Notification', backref='user', lazy=True)

    # Followers/Following relationship
    following = db.relationship(
        'User', secondary=followers,
        primaryjoin=(followers.c.follower_id == id),
        secondaryjoin=(followers.c.followed_id == id),
        backref=db.backref('followers', lazy='dynamic'),
        lazy='dynamic'
    )
    
    # Friend relationships
    friends = db.relationship(
        'Friendship', 
        foreign_keys='Friendship.user_id',
        backref=db.backref('user', lazy='joined'),
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    
    friend_requests = db.relationship(
        'Friendship',
        foreign_keys='Friendship.friend_id',
        backref=db.backref('friend', lazy='joined'),
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    
    # Groups relationship - removed the backref as it's already defined in Group model
    groups_joined = db.relationship('Group', secondary=group_members, backref='group_members')

    def set_password(self, password):
        self.password = generate_password_hash(password)
        
    def check_password(self, password):
        return check_password_hash(self.password, password)
    
    def follow(self, user):
        if not self.is_following(user):
            self.following.append(user)
            
    def unfollow(self, user):
        if self.is_following(user):
            self.following.remove(user)
            
    def is_following(self, user):
        return self.following.filter(followers.c.followed_id == user.id).count() > 0
            
    def is_followed_by(self, user):
        return self.followers.filter(followers.c.follower_id == user.id).count() > 0
    
    def get_following_count(self):
        return self.following.count()
    
    def get_followers_count(self):
        return self.followers.count()
    
    def is_friends_with(self, user):
        return Friendship.query.filter(
            ((Friendship.user_id == self.id) & (Friendship.friend_id == user.id)) |
            ((Friendship.user_id == user.id) & (Friendship.friend_id == self.id))
        ).filter(Friendship.status == 'accepted').count() > 0

    def get_avatar_url(self):
        if not self.profile_picture:
            return None
        # If stored as a color (e.g. "color:#4361ee") treat as no uploaded image
        if isinstance(self.profile_picture, str) and self.profile_picture.startswith('color:'):
            return None
        # If it's already a full URL or path, return as-is
        if isinstance(self.profile_picture, str) and (self.profile_picture.startswith('http') or self.profile_picture.startswith('/')):
            return self.profile_picture
        # Otherwise assume it's a filename in the avatars folder
        return f"/static/uploads/avatars/{self.profile_picture}"

    def __repr__(self):
        return f'<User {self.username}>'

# ------------------------------
# Group model
# ------------------------------
class Group(db.Model):
    __tablename__ = 'groups'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(50))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    
    # Changed backref name to avoid conflict
    members = db.relationship('User', secondary=group_members, backref='user_groups')
    
    def __repr__(self):
        return f'<Group {self.name}>'

# ------------------------------
# Friendship model
# ------------------------------
class Friendship(db.Model):
    __tablename__ = 'friendships'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    friend_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Friendship {self.user_id} -> {self.friend_id}>'

# ------------------------------
# Post model
# ------------------------------
class Post(db.Model):
    __tablename__ = 'posts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    media_url = db.Column(db.String(200), nullable=True)
    post_type = db.Column(db.String(20), default='post')
    mood = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    publish_at = db.Column(db.DateTime, nullable=True)
    original_post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=True)

    likes = db.relationship('Like', backref='post', lazy=True, cascade='all, delete-orphan')
    comments = db.relationship('Comment', backref='post', lazy=True, cascade='all, delete-orphan')
    shares = db.relationship('Share', backref='post', lazy=True, cascade='all, delete-orphan')
    reports = db.relationship('ContentReport', backref='post', lazy=True, cascade='all, delete-orphan')

    def like_count(self):
        return len(self.likes)
    
    def comment_count(self):
        return len(self.comments)
    
    def share_count(self):
        return len(self.shares)

    def __repr__(self):
        return f'<Post {self.id}>'

# ------------------------------
# Story model (24-hour ephemeral stories)
# ------------------------------
class Story(db.Model):
    __tablename__ = 'stories'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    media_filename = db.Column(db.String(300), nullable=False)
    media_type = db.Column(db.String(20), default='image')  # 'image' or 'video'
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)

    # Relationship back to User
    user = db.relationship('User', backref=db.backref('stories', lazy='dynamic'))

    def is_active(self):
        return self.expires_at > datetime.utcnow()

    def __repr__(self):
        return f'<Story {self.id} by {self.user_id}>'

# ------------------------------
# Reaction model for posts
# ------------------------------
class Reaction(db.Model):
    __tablename__ = 'reactions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    reaction = db.Column(db.String(10), nullable=False)  # like, love, laugh, wow, sad
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Reaction {self.reaction} by {self.user_id} on {self.post_id}>'

# Add relationship to Post
Post.reactions = db.relationship('Reaction', backref='post', lazy=True, cascade='all, delete-orphan')

# ------------------------------
# Comment model
# ------------------------------
class Comment(db.Model):
    __tablename__ = 'comments'
    
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Comment {self.id}>'

# ------------------------------
# Like model
# ------------------------------
class Like(db.Model):
    __tablename__ = 'likes'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Like {self.id}>'

# ------------------------------
# Share model
# ------------------------------
class Share(db.Model):
    __tablename__ = 'shares'
    
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Share {self.id}>'

# ------------------------------
# Message and reactions
# ------------------------------
class Message(db.Model):
    __tablename__ = 'messages'
    __table_args__ = {'extend_existing': True}
    
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    # receiver_id is nullable to allow group messages which use group_id instead
    receiver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    # group_id links a message to a Group when it's a group message
    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'), nullable=True, index=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    read_at = db.Column(db.DateTime, nullable=True)
    message_type = db.Column(db.String(20), default='text')
    # Optional media URL for images/videos attached to the message
    media_url = db.Column(db.String(300), nullable=True)
    
    reactions = db.relationship('MessageReaction', backref='message', lazy=True, cascade='all, delete-orphan')

    # Relationship to Group (nullable)
    group = db.relationship('Group', backref=db.backref('messages', lazy='dynamic'))

    def __repr__(self):
        return f'<Message {self.id}>'

class MessageReaction(db.Model):
    __tablename__ = 'message_reactions'
    
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('messages.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    reaction = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<MessageReaction {self.id}>'

# ------------------------------
# Subscription models
# ------------------------------
class SubscriptionPlan(db.Model):
    __tablename__ = 'subscription_plans'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Float, nullable=False)
    features = db.Column(db.Text, nullable=True)
    
    subscriptions = db.relationship('UserSubscription', backref='plan', lazy=True)
    
    def __repr__(self):
        return f'<SubscriptionPlan {self.name}>'

class UserSubscription(db.Model):
    __tablename__ = 'user_subscriptions'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey('subscription_plans.id'), nullable=False)
    start_date = db.Column(db.DateTime, default=datetime.utcnow)
    end_date = db.Column(db.DateTime, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    
    def __repr__(self):
        return f'<UserSubscription {self.id}>'

# ------------------------------
# Ad campaigns
# ------------------------------
class AdCampaign(db.Model):
    __tablename__ = 'ad_campaigns'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.String(200), nullable=True)
    target_url = db.Column(db.String(200), nullable=True)
    budget = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<AdCampaign {self.title}>'

# ------------------------------
# Content reports
# ------------------------------
class ContentReport(db.Model):
    __tablename__ = 'content_reports'
    
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<ContentReport {self.id}>'

# ------------------------------
# Group model
# -----------------------------
# ------------------------------
# Notification model
# ------------------------------
class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(db.String(50), nullable=False)
    related_id = db.Column(db.Integer, nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Notification {self.id} for User {self.user_id}>'

# ------------------------------
# Time Capsule model
# ------------------------------
class TimeCapsule(db.Model):
    __tablename__ = 'time_capsules'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    media_url = db.Column(db.String(200), nullable=True)
    open_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_opened = db.Column(db.Boolean, default=False)
    
    def __repr__(self):
        return f'<TimeCapsule {self.id}>'


# ------------------------------
# Site settings (key/value)
# ------------------------------
class Setting(db.Model):
    __tablename__ = 'settings'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=True)
    value_type = db.Column(db.String(20), default='string')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f'<Setting {self.key}={self.value}>'