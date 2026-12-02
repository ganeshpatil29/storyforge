"""Add character, costume, location, asset assignment, and dependency records."""
from alembic import op
import sqlalchemy as sa


revision = "0008_character_location_studio"
down_revision = "0007_story_approval_delete_rule"
branch_labels = None
depends_on = None


def _entity(table: str, parent: str, unique_name: str) -> None:
    op.create_table(table,
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column(parent, sa.String(36), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint([parent], ["characters.id" if parent == "character_id" else "projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )


def _versions(table: str, parent: str, parent_table: str, unique_name: str) -> None:
    op.create_table(table,
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column(parent, sa.String(36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("profile", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint([parent], [f"{parent_table}.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(parent, "version_number", name=unique_name),
    )
    op.create_index(f"ix_{table}_{parent}", table, [parent])


def upgrade() -> None:
    _entity("characters", "project_id", "uq_character_name")
    op.create_index("ix_characters_project_id", "characters", ["project_id"])
    _versions("character_versions", "character_id", "characters", "uq_character_version_number")
    _entity("character_costumes", "character_id", "uq_costume_name")
    op.create_index("ix_character_costumes_character_id", "character_costumes", ["character_id"])
    _versions("costume_versions", "costume_id", "character_costumes", "uq_costume_version_number")
    _entity("locations", "project_id", "uq_location_name")
    op.create_index("ix_locations_project_id", "locations", ["project_id"])
    _versions("location_versions", "location_id", "locations", "uq_location_version_number")
    op.create_table("creative_asset_assignments",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("owner_type", sa.String(24), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_version_id", sa.String(36), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=False),
        sa.Column("asset_version_id", sa.String(36), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_version_id"], ["asset_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_type", "owner_version_id", "asset_version_id", "purpose", name="uq_creative_asset_assignment"),
    )
    for column in ("project_id", "owner_id", "owner_version_id", "asset_id", "asset_version_id"):
        op.create_index(f"ix_creative_asset_assignments_{column}", "creative_asset_assignments", [column])
    op.create_table("creative_dependencies",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=False),
        sa.Column("target_type", sa.String(24), nullable=False),
        sa.Column("target_id", sa.String(36), nullable=False),
        sa.Column("relation", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_type", "source_id", "target_type", "target_id", "relation", name="uq_creative_dependency"),
    )
    for column in ("project_id", "source_id", "target_id"):
        op.create_index(f"ix_creative_dependencies_{column}", "creative_dependencies", [column])
    with op.batch_alter_table("approvals") as batch:
        for column, table in (("character_version_id", "character_versions"), ("location_version_id", "location_versions"), ("costume_version_id", "costume_versions")):
            batch.add_column(sa.Column(column, sa.String(36), nullable=True))
            batch.create_foreign_key(f"fk_approvals_{column}_{table}", table, [column], ["id"], ondelete="SET NULL")
    for column in ("character_version_id", "location_version_id", "costume_version_id"):
        op.create_index(f"ix_approvals_{column}", "approvals", [column])


def downgrade() -> None:
    for column in ("character_version_id", "location_version_id", "costume_version_id"):
        op.drop_index(f"ix_approvals_{column}", table_name="approvals")
    with op.batch_alter_table("approvals") as batch:
        for column, table in (("character_version_id", "character_versions"), ("location_version_id", "location_versions"), ("costume_version_id", "costume_versions")):
            batch.drop_constraint(f"fk_approvals_{column}_{table}", type_="foreignkey")
            batch.drop_column(column)
    for column in ("project_id", "source_id", "target_id"):
        op.drop_index(f"ix_creative_dependencies_{column}", table_name="creative_dependencies")
    op.drop_table("creative_dependencies")
    for column in ("project_id", "owner_id", "owner_version_id", "asset_id", "asset_version_id"):
        op.drop_index(f"ix_creative_asset_assignments_{column}", table_name="creative_asset_assignments")
    op.drop_table("creative_asset_assignments")
    for table, parent in (("location_versions", "location_id"), ("locations", "project_id"), ("costume_versions", "costume_id"), ("character_costumes", "character_id"), ("character_versions", "character_id"), ("characters", "project_id")):
        if table.endswith("_versions"):
            op.drop_index(f"ix_{table}_{parent}", table_name=table)
        elif table in {"locations", "characters"}:
            op.drop_index(f"ix_{table}_{parent}", table_name=table)
        elif table == "character_costumes":
            op.drop_index("ix_character_costumes_character_id", table_name=table)
        op.drop_table(table)
