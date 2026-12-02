"""Preserve each asset version's original filename."""
from alembic import op
import sqlalchemy as sa


revision = "0004_asset_version_filenames"
down_revision = "0003_local_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("asset_versions", sa.Column("original_filename", sa.String(length=255), nullable=True))
    op.execute("UPDATE asset_versions SET original_filename = (SELECT original_filename FROM assets WHERE assets.id = asset_versions.asset_id)")
    with op.batch_alter_table("asset_versions") as batch:
        batch.alter_column("original_filename", existing_type=sa.String(length=255), nullable=False)


def downgrade() -> None:
    op.drop_column("asset_versions", "original_filename")
