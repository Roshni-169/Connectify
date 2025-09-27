from flask import Flask
from app import app, db
from models import User, Post, Group, Message, Like, Comment, Share, SubscriptionPlan, UserSubscription, AdCampaign, ContentReport
from werkzeug.security import generate_password_hash

def init_database():
    with app.app_context():
        # Drop all tables and recreate them
        db.drop_all()
        db.create_all()
        print("Database tables created successfully!")
        
        # Create sample users including an admin user
        hashed_password = generate_password_hash('password123')
        admin_user = User(
            username='admin', 
            email='admin@example.com', 
            password=hashed_password,
            bio='System Administrator',
            location='Server Room',
            is_admin=True  # Add this line
        )
        
        user1 = User(
            username='john_doe', 
            email='john@example.com', 
            password=hashed_password,
            bio='Web developer and photography enthusiast', 
            location='New York',
            is_admin=False  # Add this line
        )
        
        user2 = User(
            username='jane_smith', 
            email='jane@example.com', 
            password=hashed_password,
            bio='Digital artist and music lover', 
            location='Los Angeles',
            is_admin=False  # Add this line
        )
        
        user3 = User(
            username='alex_wong', 
            email='alex@example.com', 
            password=hashed_password,
            bio='Fitness coach and nutrition expert', 
            location='Chicago',
            is_admin=False  # Add this line
        )
        
        db.session.add_all([admin_user, user1, user2, user3])
        db.session.commit()

        # Create sample groups
        group1 = Group(
            name='Web Developers', 
            description='A community for web developers to share knowledge and projects',
            category='technology', 
            created_by=admin_user.id
        )
        
        group2 = Group(
            name='Photography Enthusiasts', 
            description='For everyone who loves photography',
            category='art', 
            created_by=user1.id
        )
        
        group3 = Group(
            name='Fitness Community', 
            description='Get fit together and share your progress',
            category='other', 
            created_by=user2.id
        )
        
        db.session.add_all([group1, group2, group3])
        db.session.commit()

        # Create sample posts
        post1 = Post(
            content='Just finished my morning meditation. Feeling refreshed and ready for the day! 🧘‍♀️',
            user_id=user1.id, 
            mood='chill'
        )
        
        post2 = Post(
            content='Beautiful sunset from my balcony tonight. Sometimes it\'s the simple things that bring the most joy. 🌅',
            user_id=user2.id, 
            mood='happy'
        )
        
        post3 = Post(
            content='Just launched my new website! Check it out and let me know what you think. 🚀',
            user_id=user3.id, 
            mood='inspired'
        )
        
        db.session.add_all([post1, post2, post3])
        db.session.commit()
        
        print("Sample data added successfully!")

if __name__ == '__main__':
    init_database()

   # In your __init__.py
app = Flask(__name__, static_folder='static') 