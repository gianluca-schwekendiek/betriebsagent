"""knowledge: the kind of an article, `article` or `mail_template` (decision 0060)

Revision ID: 0030_article_kind
Revises: 0029_mail_privacy
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_article_kind"
down_revision: str | Sequence[str] | None = "0029_mail_privacy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KNOWLEDGE = "knowledge"


def upgrade() -> None:
    op.add_column(
        "articles",
        sa.Column("kind", sa.String(length=16), server_default="article", nullable=False),
        schema=KNOWLEDGE,
    )
    op.create_check_constraint(
        op.f("ck_articles_kind"),
        "articles",
        "kind IN ('article', 'mail_template')",
        schema=KNOWLEDGE,
    )


def downgrade() -> None:
    """Templates become normal articles of the older code; their text stays."""
    op.drop_constraint(op.f("ck_articles_kind"), "articles", schema=KNOWLEDGE)
    op.drop_column("articles", "kind", schema=KNOWLEDGE)
