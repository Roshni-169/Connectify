"""add post_type to posts

Revision ID: 4e8b2c1a9d0f
Revises: 3b1f5e6a7d8
Create Date: 2025-11-13 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '4e8b2c1a9d0f'
down_revision = '3b1f5e6a7d8'
branch_labels = None
depends_on = None


def upgrade():
    # Add post_type column to posts; use server_default to initialize existing rows
    op.add_column('posts', sa.Column('post_type', sa.String(length=20), nullable=False, server_default=sa.text("'post'")))
    # Optional: if you want an index for filtering by post_type in future, add it here
    # op.create_index('ix_posts_post_type', 'posts', ['post_type'])


def downgrade():
    # Drop the post_type column
    # op.drop_index('ix_posts_post_type', table_name='posts')
    op.drop_column('posts', 'post_type')
