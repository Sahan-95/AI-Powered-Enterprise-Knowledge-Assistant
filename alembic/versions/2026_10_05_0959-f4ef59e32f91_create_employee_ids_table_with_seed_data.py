"""create employee_ids table with seed data

Revision ID: f4ef59e32f91
Revises: b2c3d4e5f6a7
Create Date: 2026-10-05 09:59:31.843542

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f4ef59e32f91'
down_revision: Union[str, Sequence[str], None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _generate_employee_ids() -> list[dict[str, object]]:
    """Return seed data for employee identifiers DT/EMP/000001..000010."""

    return [
        {
            "employee_id": f"DT/EMP/{index:06d}",
            "is_active": True,
        }
        for index in range(1, 11)
    ]


def upgrade() -> None:
    """Create ``employee_ids`` table and seed the first ten identifiers."""

    op.create_table(
        'employee_ids',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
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
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id'),
    )

    op.bulk_insert(
        sa.table(
            'employee_ids',
            sa.column('employee_id', sa.String(length=20)),
            sa.column('is_active', sa.Boolean()),
        ),
        _generate_employee_ids(),
    )


def downgrade() -> None:
    """Drop ``employee_ids`` table."""

    op.drop_table('employee_ids')
