"""Add project creative metadata and episode planning fields."""
from alembic import op
import sqlalchemy as sa

revision = "0002_project_episode_metadata"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("language", sa.String(length=20), nullable=True))
    op.add_column("projects", sa.Column("genre", sa.String(length=80), nullable=True))
    op.add_column("projects", sa.Column("target_duration_minutes", sa.Integer(), nullable=True))
    op.add_column("projects", sa.Column("creative_guidelines", sa.Text(), nullable=True))
    op.execute("UPDATE projects SET language = 'hi', genre = 'drama', target_duration_minutes = 15, creative_guidelines = ''")
    with op.batch_alter_table("projects") as batch:
        batch.alter_column("language", existing_type=sa.String(length=20), nullable=False)
        batch.alter_column("genre", existing_type=sa.String(length=80), nullable=False)
        batch.alter_column("target_duration_minutes", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("creative_guidelines", existing_type=sa.Text(), nullable=False)
    op.add_column("episodes", sa.Column("synopsis", sa.Text(), nullable=True))
    op.add_column("episodes", sa.Column("target_duration_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("episodes", "target_duration_minutes")
    op.drop_column("episodes", "synopsis")
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("creative_guidelines")
        batch.drop_column("target_duration_minutes")
        batch.drop_column("genre")
        batch.drop_column("language")
