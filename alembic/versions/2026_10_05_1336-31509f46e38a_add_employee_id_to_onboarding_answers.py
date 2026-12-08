"""add employee_id to onboarding_answers

Revision ID: 31509f46e38a
Revises: f4ef59e32f91
Create Date: 2026-10-05 13:36:23.850293

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '31509f46e38a'
down_revision: Union[str, Sequence[str], None] = 'f4ef59e32f91'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable ``employee_id`` column to ``onboarding_answers``.

    The column records the validated employee code (e.g.
    ``DT/EMP/000001``) the user supplied on their first message.  It is
    populated at the same time as ``session_id`` (now issued up-front on
    the first validated message).  Existing rows are left ``NULL``
    because they were created before this feature.
    """

    op.add_column(
        'onboarding_answers',
        sa.Column('employee_id', sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    """Drop the ``employee_id`` column from ``onboarding_answers``."""

    op.drop_column('onboarding_answers', 'employee_id')
