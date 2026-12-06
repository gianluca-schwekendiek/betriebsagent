"""knowledge: articles written in the interface and their versions (decision 0047)

`knowledge.article_versions` is append-only: the runtime role may only insert and read.

Revision ID: 0020_knowledge_articles
Revises: 0019_config
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020_knowledge_articles"
down_revision: str | Sequence[str] | None = "0019_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "knowledge"
# The runtime role (DB_USER in docker-compose.yml, migration 0017).
RUNTIME_ROLE = "app"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "articles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("public", sa.Boolean(), nullable=False),
        sa.Column("roles", postgresql.ARRAY(sa.String(length=32)), nullable=False),
        sa.Column("areas", postgresql.ARRAY(sa.String(length=32)), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("updated_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "public OR (cardinality(roles) > 0 AND cardinality(areas) > 0)",
            name=op.f("ck_articles_access"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_articles_version")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_articles")),
        schema=SCHEMA,
    )
    op.create_table(
        "article_versions",
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("public", sa.Boolean(), nullable=False),
        sa.Column("roles", postgresql.ARRAY(sa.String(length=32)), nullable=False),
        sa.Column("areas", postgresql.ARRAY(sa.String(length=32)), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "action IN ('create', 'edit', 'access', 'revert', 'archive')",
            name=op.f("ck_article_versions_action"),
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["knowledge.articles.id"],
            name=op.f("fk_article_versions_article_id_articles"),
        ),
        sa.PrimaryKeyConstraint("article_id", "version", name=op.f("pk_article_versions")),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_article_versions_changed_by"), "article_versions", ["changed_by"], schema=SCHEMA
    )
    op.execute(sa.text(f"REVOKE UPDATE, DELETE ON knowledge.article_versions FROM {RUNTIME_ROLE}"))


def downgrade() -> None:
    op.drop_table("article_versions", schema=SCHEMA)
    op.drop_table("articles", schema=SCHEMA)
