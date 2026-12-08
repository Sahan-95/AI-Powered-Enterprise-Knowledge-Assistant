"""create chat_sessions and chat_messages tables

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-10-02 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create ``chat_sessions`` and ``chat_messages`` tables.

    These are brand-new tables; existing tables are not altered.  No
    backfill is needed because there is no prior chat history to migrate.
    """

    op.create_table(
        'chat_sessions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column(
            'onboarding_answer_id',
            sa.UUID(),
            nullable=True,
        ),
        sa.Column('first_message', sa.Text(), nullable=True),
        sa.Column('title', sa.String(length=300), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['onboarding_answer_id'],
            ['onboarding_answers.id'],
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_table(
        'chat_messages',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('session_id', sa.UUID(), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('sequence_number', sa.Integer(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['session_id'],
            ['chat_sessions.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
    )

    # Index to speed up "fetch all messages for a session ordered by
    # sequence" — the most common query for chat history.
    op.create_index(
        'ix_chat_messages_session_id_sequence_number',
        'chat_messages',
        ['session_id', 'sequence_number'],
    )


def downgrade() -> None:
    """Drop ``chat_messages`` then ``chat_sessions``."""

    op.drop_index(
        'ix_chat_messages_session_id_sequence_number',
        table_name='chat_messages',
    )
    op.drop_table('chat_messages')
    op.drop_table('chat_sessions')
