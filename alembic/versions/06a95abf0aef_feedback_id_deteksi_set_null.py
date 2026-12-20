"""feedback id_deteksi set null

Revision ID: 06a95abf0aef
Revises: 4d2e9a7c1b38
Create Date: 2026-12-20 16:49:58.680605

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '06a95abf0aef'
down_revision: Union[str, Sequence[str], None] = '4d2e9a7c1b38'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("feedback_id_deteksi_fkey", "feedback", type_="foreignkey")
    op.create_foreign_key(
        "feedback_id_deteksi_fkey",
        "feedback",
        "histori_deteksi",
        ["id_deteksi"],
        ["id_deteksi"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("feedback_id_deteksi_fkey", "feedback", type_="foreignkey")
    op.create_foreign_key(
        "feedback_id_deteksi_fkey",
        "feedback",
        "histori_deteksi",
        ["id_deteksi"],
        ["id_deteksi"],
        ondelete="CASCADE",
    )