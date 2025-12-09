"""add media_url to messages

Revision ID: 3b1f5e6a7d8
Revises: 2b3a1c6e9f1a
Create Date: 2025-11-10 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '3b1f5e6a7d8'
down_revision = '2b3a1c6e9f1a'
branch_labels = None
depends_on = None


def upgrade():
    # Add media_url column to messages (nullable)
    op.add_column('messages', sa.Column('media_url', sa.String(length=300), nullable=True))


def downgrade():
    # Drop media_url column
    op.drop_column('messages', 'media_url')
