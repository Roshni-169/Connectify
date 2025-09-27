from app import create_app
from extensions import db
from models import User, Post, Comment, Like, Group, Message, Share, SubscriptionPlan, UserSubscription, AdCampaign, ContentReport

app = create_app()

with app.app_context():
    # Create all tables
    db.create_all()
    print("All database tables created successfully!")
    
    # Add sample data
    from werkzeug.security import generate_password_hash
    from datetime import datetime, timedelta
    
    # Create sample users
    hashed_password = generate_password_hash('password123')
    user1 = User(username='john_doe', email='john@example.com', password=hashed_password,
                bio='Web developer and photography enthusiast', location='New York', email_verified=True)
    user2 = User(username='jane_smith', email='jane@example.com', password=hashed_password,
                bio='Digital artist and music lover', location='Los Angeles', email_verified=True)
    user3 = User(username='alex_wong', email='alex@example.com', password=hashed_password,
                bio='Fitness coach and nutrition expert', location='Chicago', email_verified=True)
    
    db.session.add_all([user1, user2, user3])
    db.session.commit()
    
    # Create sample posts
    post1 = Post(content='Just finished my morning meditation. Feeling refreshed and ready for the day! 🧘‍♀️',
                user_id=user1.id, mood='chill')
    post2 = Post(content='Beautiful sunset from my balcony tonight. Sometimes it\'s the simple things that bring the most joy. 🌅',
                user_id=user2.id, mood='happy')
    post3 = Post(content='Just launched my new website! Check it out and let me know what you think. 🚀',
                user_id=user3.id, mood='inspired')
    
    db.session.add_all([post1, post2, post3])
    db.session.commit()
    
    print("Sample data added successfully!")