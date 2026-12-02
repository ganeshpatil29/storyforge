"""Add recoverable queue metadata and exact-version approval links."""
from alembic import op
import sqlalchemy as sa


revision = "0005_recoverable_jobs_approvals"
down_revision = "0004_asset_version_filenames"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("idempotency_key", sa.String(length=128), nullable=True))
    op.add_column("jobs", sa.Column("request_hash", sa.String(length=64), nullable=True))
    op.add_column("jobs", sa.Column("active_key", sa.String(length=64), nullable=True))
    op.add_column("jobs", sa.Column("worker_id", sa.String(length=120), nullable=True))
    op.add_column("jobs", sa.Column("lease_token", sa.String(length=36), nullable=True))
    op.add_column("jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False))
    op.add_column("jobs", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("jobs", sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False))
    op.add_column("jobs", sa.Column("timeout_seconds", sa.Integer(), server_default="1800", nullable=False))
    op.add_column("jobs", sa.Column("retry_delay_seconds", sa.Integer(), server_default="10", nullable=False))
    op.add_column("jobs", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column("jobs", sa.Column("error_details", sa.JSON(), nullable=True))
    op.execute("UPDATE jobs SET idempotency_key = 'legacy-' || id, request_hash = 'legacy-' || id WHERE idempotency_key IS NULL")
    with op.batch_alter_table("jobs") as batch:
        batch.alter_column("idempotency_key", existing_type=sa.String(length=128), nullable=False)
        batch.alter_column("request_hash", existing_type=sa.String(length=64), nullable=False)
    op.create_index("uq_jobs_idempotency_key", "jobs", ["idempotency_key"], unique=True)
    op.create_index("uq_jobs_active_key", "jobs", ["active_key"], unique=True)

    with op.batch_alter_table("approvals") as batch:
        batch.add_column(sa.Column("asset_version_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key("fk_approvals_asset_version_id_asset_versions", "asset_versions", ["asset_version_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_approvals_asset_version_id", "approvals", ["asset_version_id"])
    op.execute("UPDATE approvals SET decision = 'stale' WHERE asset_version_id IS NULL")


def downgrade() -> None:
    op.drop_index("ix_approvals_asset_version_id", table_name="approvals")
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_asset_version_id_asset_versions", type_="foreignkey")
        batch.drop_column("asset_version_id")
    op.drop_index("uq_jobs_active_key", table_name="jobs")
    op.drop_index("uq_jobs_idempotency_key", table_name="jobs")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("error_details")
        batch.drop_column("error_message")
        batch.drop_column("retry_delay_seconds")
        batch.drop_column("timeout_seconds")
        batch.drop_column("max_attempts")
        batch.drop_column("attempt_count")
        batch.drop_column("finished_at")
        batch.drop_column("started_at")
        batch.drop_column("available_at")
        batch.drop_column("heartbeat_at")
        batch.drop_column("lease_token")
        batch.drop_column("worker_id")
        batch.drop_column("active_key")
        batch.drop_column("request_hash")
        batch.drop_column("idempotency_key")
