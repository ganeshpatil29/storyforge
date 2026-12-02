"""Allow related project deletions to clear story approval version links."""
from alembic import op


revision = "0007_story_approval_delete_rule"
down_revision = "0006_story_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_story_version_id_story_versions", type_="foreignkey")
        batch.create_foreign_key("fk_approvals_story_version_id_story_versions", "story_versions", ["story_version_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_story_version_id_story_versions", type_="foreignkey")
        batch.create_foreign_key("fk_approvals_story_version_id_story_versions", "story_versions", ["story_version_id"], ["id"], ondelete="RESTRICT")
