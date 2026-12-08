"""drop onboarding_answer_id and add employee_id to chat_sessions

Revision ID: 291054a402b1
Revises: 31509f46e38a
Create Date: 2026-10-05 14:16:58.417137

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '291054a402b1'
down_revision: Union[str, Sequence[str], None] = '31509f46e38a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop ``onboarding_answer_id`` and add ``employee_id`` to ``chat_sessions``.

    The chat session is now created **before** onboarding answers are
    collected (on the user's first validated message), so the
    ``onboarding_answer_id`` foreign key is no longer needed — the
    relationship is reversed: ``onboarding_answers.session_id`` points
    back to ``chat_sessions.id``.

    The ``employee_id`` column records the validated employee code
    supplied on the first message.
    """

    op.drop_constraint(
        'chat_sessions_onboarding_answer_id_fkey',
        'chat_sessions',
        type_='foreignkey',
    )
    op.drop_column('chat_sessions', 'onboarding_answer_id')
    op.add_column(
        'chat_sessions',
        sa.Column('employee_id', sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    """Restore ``onboarding_answer_id`` and drop ``employee_id``."""

    op.drop_column('chat_sessions', 'employee_id')
    op.add_column(
        'chat_sessions',
        sa.Column(
            'onboarding_answer_id',
            sa.UUID(),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        'chat_sessions_onboarding_answer_id_fkey',
        'chat_sessions',
        'onboarding_answers',
        ['onboarding_answer_id'],
        ['id'],
        ondelete='SET NULL',
    )
