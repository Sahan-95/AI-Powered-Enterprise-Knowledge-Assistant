"""add session_id to onboarding_answers

Revision ID: a1b2c3d4e5f6
Revises: 650fc1d234cb
Create Date: 2026-10-02 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '650fc1d234cb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable ``session_id`` column to ``onboarding_answers``.

    Existing rows (all of which are ``complete`` from before this change)
    are backfilled with a freshly generated UUID so every completed
    onboarding record has a non-null session id going forward.
    """

    op.add_column(
        'onboarding_answers',
        sa.Column(
            'session_id',
            sa.UUID(),
            nullable=True,
        ),
    )

    # Backfill existing rows with a generated UUID per row.
    op.execute(
        """
        UPDATE onboarding_answers
        SET session_id = gen_random_uuid()
        WHERE session_id IS NULL
        """
    )


def downgrade() -> None:
    """Remove the ``session_id`` column from ``onboarding_answers``."""

    op.drop_column('onboarding_answers', 'session_id')
