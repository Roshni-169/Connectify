-- Connectify Database Schema
-- File: schema.sql
-- Location: /your-project-root/schema.sql

-- Create database
CREATE DATABASE IF NOT EXISTS connectify;
USE connectify;

-- Users table
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(80) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    password VARCHAR(200) NOT NULL,
    bio TEXT,
    profile_picture VARCHAR(255) DEFAULT NULL,
    location VARCHAR(100) DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Posts table
CREATE TABLE posts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    content TEXT NOT NULL,
    image_url VARCHAR(255) DEFAULT NULL,
    mood ENUM('happy', 'chill', 'sad', 'inspired') DEFAULT NULL,
    is_time_capsule BOOLEAN DEFAULT FALSE,
    publish_at DATETIME DEFAULT NULL,
    is_story BOOLEAN DEFAULT FALSE,
    story_expires_at DATETIME DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id INT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Groups table
CREATE TABLE groups (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    category ENUM('technology', 'art', 'music', 'sports', 'gaming', 'education', 'business', 'other') DEFAULT 'other',
    is_public BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_by INT NOT NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
);

-- User-Group association table (many-to-many relationship)
CREATE TABLE user_groups (
    user_id INT,
    group_id INT,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_admin BOOLEAN DEFAULT FALSE,
    PRIMARY KEY (user_id, group_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
);

-- Group posts table
CREATE TABLE group_posts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    content TEXT NOT NULL,
    image_url VARCHAR(255) DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id INT NOT NULL,
    group_id INT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
);

-- Messages table
CREATE TABLE messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    content TEXT NOT NULL,
    is_silent BOOLEAN DEFAULT FALSE,
    scheduled_for DATETIME DEFAULT NULL,
    sent_at DATETIME DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sender_id INT NOT NULL,
    receiver_id INT NOT NULL,
    FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (receiver_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Likes table
CREATE TABLE likes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id INT NOT NULL,
    post_id INT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
    UNIQUE KEY unique_like (user_id, post_id)
);

-- Comments table
CREATE TABLE comments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id INT NOT NULL,
    post_id INT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
);

-- Follows table
CREATE TABLE follows (
    id INT AUTO_INCREMENT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    follower_id INT NOT NULL,
    following_id INT NOT NULL,
    FOREIGN KEY (follower_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (following_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE KEY unique_follow (follower_id, following_id)
);

-- Notifications table
CREATE TABLE notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    type ENUM('like', 'comment', 'follow', 'message', 'group_invite') NOT NULL,
    content TEXT,
    is_read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id INT NOT NULL,
    related_id INT DEFAULT NULL, -- ID of the related item (post, comment, etc.)
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Sessions table for user authentication
CREATE TABLE sessions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    session_id VARCHAR(255) NOT NULL UNIQUE,
    user_id INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Insert sample data
INSERT INTO users (username, email, password, bio, location) VALUES
('john_doe', 'john@example.com', '$2b$10$examplehashedpassword', 'Web developer and photography enthusiast', 'New York'),
('jane_smith', 'jane@example.com', '$2b$10$examplehashedpassword', 'Digital artist and music lover', 'Los Angeles'),
('alex_wong', 'alex@example.com', '$2b$10$examplehashedpassword', 'Fitness coach and nutrition expert', 'Chicago');

INSERT INTO groups (name, description, category, created_by) VALUES
('Web Developers', 'A community for web developers to share knowledge and projects', 'technology', 1),
('Photography Enthusiasts', 'For everyone who loves photography', 'art', 2),
('Fitness Community', 'Get fit together and share your progress', 'other', 3);

INSERT INTO user_groups (user_id, group_id, is_admin) VALUES
(1, 1, TRUE),
(2, 1, FALSE),
(3, 1, FALSE),
(2, 2, TRUE),
(1, 2, FALSE),
(3, 3, TRUE);

INSERT INTO posts (content, user_id, mood) VALUES
('Just finished my morning meditation. Feeling refreshed and ready for the day! 🧘‍♀️', 1, 'chill'),
('Beautiful sunset from my balcony tonight. Sometimes it''s the simple things that bring the most joy. 🌅', 2, 'happy'),
('Just launched my new website! Check it out and let me know what you think. 🚀', 3, 'inspired');

INSERT INTO group_posts (content, user_id, group_id) VALUES
('Does anyone have experience with React hooks? I''m having trouble with useEffect.', 1, 1),
('Check out this amazing photo I took at the beach yesterday!', 2, 2),
('New workout routine is showing great results! Who else is on a fitness journey?', 3, 3);

-- Create indexes for better performance
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_username ON users(username);
CREATE INDEX idx_posts_user_id ON posts(user_id);
CREATE INDEX idx_posts_created_at ON posts(created_at);
CREATE INDEX idx_posts_publish_at ON posts(publish_at);
CREATE INDEX idx_group_posts_group_id ON group_posts(group_id);
CREATE INDEX idx_messages_sender_id ON messages(sender_id);
CREATE INDEX idx_messages_receiver_id ON messages(receiver_id);
CREATE INDEX idx_sessions_user_id ON sessions(user_id);
CREATE INDEX idx_sessions_expires_at ON sessions(expires_at);