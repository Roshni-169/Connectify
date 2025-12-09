"""add group_id to messages

Revision ID: 2b3a1c6e9f1a
Revises: 16c4fa83f466
Create Date: 2025-11-09 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '2b3a1c6e9f1a'
down_revision = '16c4fa83f466'
branch_labels = None
depends_on = None


def upgrade():
    # Add group_id column to messages (nullable)
    op.add_column('messages', sa.Column('group_id', sa.Integer(), nullable=True))
    # Create index for group_id
    op.create_index('ix_messages_group_id', 'messages', ['group_id'])
    # Create foreign key to groups.id
    op.create_foreign_key('fk_messages_group_id_groups', 'messages', 'groups', ['group_id'], ['id'])

    # Make receiver_id nullable to allow group messages without a receiver
    op.alter_column('messages', 'receiver_id', existing_type=sa.INTEGER(), nullable=True)


def downgrade():
    # Revert receiver_id nullable
    op.alter_column('messages', 'receiver_id', existing_type=sa.INTEGER(), nullable=False)
    # Drop FK and index then drop column
    op.drop_constraint('fk_messages_group_id_groups', 'messages', type_='foreignkey')
    op.drop_index('ix_messages_group_id', table_name='messages')
    op.drop_column('messages', 'group_id')
