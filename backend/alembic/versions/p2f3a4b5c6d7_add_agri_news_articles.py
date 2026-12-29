"""add agri_news_articles table for persisted live RSS news

Revision ID: p2f3a4b5c6d7
Revises: o1e2f3a4b5c6
Create Date: 2026-12-29 23:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "p2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "o1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_NAME = "agri_news_articles"
UNIQUE_NAME = "uq_agri_news_articles_url_hash"
URL_HASH_INDEX = "ix_agri_news_articles_url_hash"
PUBLISHED_INDEX = "ix_agri_news_articles_published_at"
COMPOSITE_INDEX = "ix_agri_news_articles_state_topic_published"


def upgrade() -> None:
    """Idempotently create agri_news_articles table and lookup indexes."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if TABLE_NAME not in set(inspector.get_table_names()):
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("url_hash", sa.String(length=64), nullable=False),
            sa.Column("source_url", sa.Text(), nullable=False),
            sa.Column("title", sa.String(length=500), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("key_takeaways_json", sa.Text(), nullable=False),
            sa.Column("topic", sa.Integer(), nullable=False),
            sa.Column("state", sa.String(length=120), nullable=False),
            sa.Column("source", sa.String(length=150), nullable=False),
            sa.Column("image_url", sa.Text(), nullable=False),
            sa.Column("published_at", sa.DateTime(), nullable=False),
            sa.Column("fetched_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("url_hash", name=UNIQUE_NAME),
        )

    inspector = sa.inspect(conn)
    existing_indexes = {idx.get("name") for idx in inspector.get_indexes(TABLE_NAME)}
    if URL_HASH_INDEX not in existing_indexes:
        op.create_index(URL_HASH_INDEX, TABLE_NAME, ["url_hash"], unique=True)
    if PUBLISHED_INDEX not in existing_indexes:
        op.create_index(PUBLISHED_INDEX, TABLE_NAME, ["published_at"], unique=False)
    if COMPOSITE_INDEX not in existing_indexes:
        op.create_index(COMPOSITE_INDEX, TABLE_NAME, ["state", "topic", "published_at"], unique=False)


def downgrade() -> None:
    """Idempotently drop agri_news_articles table and lookup indexes."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx.get("name") for idx in inspector.get_indexes(TABLE_NAME)}
    for idx_name in (COMPOSITE_INDEX, PUBLISHED_INDEX, URL_HASH_INDEX):
        if idx_name in existing_indexes:
            op.drop_index(idx_name, table_name=TABLE_NAME)

    op.drop_table(TABLE_NAME)
