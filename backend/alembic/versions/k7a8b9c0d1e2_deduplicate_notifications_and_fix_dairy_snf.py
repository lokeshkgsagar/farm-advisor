"""deduplicate scheme notifications, add unique constraint, and fix cow SNF rates

Revision ID: k7a8b9c0d1e2
Revises: j6f7a8b9c0d1
Create Date: 2026-12-13 03:00:00.000000

"""
from typing import Dict, List, Sequence, Tuple, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "k7a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "j6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UQ_NAME = "uq_notifications_scheme_code_deadline"


def _deduplicate_notifications(conn: sa.Connection, inspector: sa.Inspector) -> None:
    tables = set(inspector.get_table_names())
    if "notifications" not in tables:
        return

    rows = conn.execute(
        sa.text(
            "SELECT id, scheme_code, title, application_end_date "
            "FROM notifications"
        )
    ).fetchall()

    if not rows:
        return

    # Group first by non-empty scheme_code, fallback to normalized title
    groups: Dict[str, List[Tuple[int, str, str, str]]] = {}
    for row in rows:
        nid = int(row[0])
        code = (row[1] or "").strip()
        title = (row[2] or "").strip()
        end_date = (row[3] or "").strip()
        key = f"code:{code.lower()}" if code else f"title:{title.lower()}"
        groups.setdefault(key, []).append((nid, code, title, end_date))

    # Also catch duplicates where one row has scheme_code and another legacy row has same title without scheme_code
    title_to_code_key: Dict[str, str] = {}
    for key, items in list(groups.items()):
        if key.startswith("code:"):
            for _, _, title, _ in items:
                if title:
                    title_to_code_key.setdefault(title.lower(), key)

    merged_groups: Dict[str, List[Tuple[int, str, str, str]]] = {}
    for key, items in groups.items():
        if key.startswith("title:"):
            t_low = key[len("title:"):]
            target_key = title_to_code_key.get(t_low, key)
        else:
            target_key = key
        merged_groups.setdefault(target_key, []).extend(items)

    has_farmer_checklists = "farmer_scheme_checklists" in tables
    has_legacy_progress = "notification_checklist_progress" in tables

    for items in merged_groups.values():
        if len(items) <= 1:
            continue
        # Keep the latest application_end_date (tie-break highest id)
        sorted_items = sorted(items, key=lambda x: (x[3], x[0]), reverse=True)
        keep_id = sorted_items[0][0]
        dup_ids = [item[0] for item in sorted_items[1:]]

        for dup_id in dup_ids:
            if has_farmer_checklists:
                chk_rows = conn.execute(
                    sa.text(
                        "SELECT id, farmer_id FROM farmer_scheme_checklists "
                        "WHERE scheme_id = :dup_id"
                    ),
                    {"dup_id": dup_id},
                ).fetchall()
                for chk_id, farmer_id in chk_rows:
                    exists = conn.execute(
                        sa.text(
                            "SELECT id FROM farmer_scheme_checklists "
                            "WHERE farmer_id = :fid AND scheme_id = :keep_id"
                        ),
                        {"fid": farmer_id, "keep_id": keep_id},
                    ).fetchone()
                    if exists:
                        conn.execute(
                            sa.text("DELETE FROM farmer_scheme_checklists WHERE id = :cid"),
                            {"cid": chk_id},
                        )
                    else:
                        conn.execute(
                            sa.text(
                                "UPDATE farmer_scheme_checklists SET scheme_id = :keep_id "
                                "WHERE id = :cid"
                            ),
                            {"keep_id": keep_id, "cid": chk_id},
                        )

            if has_legacy_progress:
                prog_rows = conn.execute(
                    sa.text(
                        "SELECT id, user_id, doc_key FROM notification_checklist_progress "
                        "WHERE notification_id = :dup_id"
                    ),
                    {"dup_id": dup_id},
                ).fetchall()
                for prog_id, uid, doc_key in prog_rows:
                    if uid is None:
                        exists = conn.execute(
                            sa.text(
                                "SELECT id FROM notification_checklist_progress "
                                "WHERE notification_id = :keep_id AND user_id IS NULL AND doc_key = :dk"
                            ),
                            {"keep_id": keep_id, "dk": doc_key},
                        ).fetchone()
                    else:
                        exists = conn.execute(
                            sa.text(
                                "SELECT id FROM notification_checklist_progress "
                                "WHERE notification_id = :keep_id AND user_id = :uid AND doc_key = :dk"
                            ),
                            {"keep_id": keep_id, "uid": uid, "dk": doc_key},
                        ).fetchone()
                    if exists:
                        conn.execute(
                            sa.text("DELETE FROM notification_checklist_progress WHERE id = :pid"),
                            {"pid": prog_id},
                        )
                    else:
                        conn.execute(
                            sa.text(
                                "UPDATE notification_checklist_progress SET notification_id = :keep_id "
                                "WHERE id = :pid"
                            ),
                            {"keep_id": keep_id, "pid": prog_id},
                        )

            conn.execute(
                sa.text("DELETE FROM notifications WHERE id = :dup_id"),
                {"dup_id": dup_id},
            )


def upgrade() -> None:
    """Idempotently deduplicate schemes, enforce (scheme_code, application_end_date) uniqueness, and fix Cow SNF slabs."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "notifications" in tables:
        _deduplicate_notifications(conn, inspector)

        existing_uqs = {
            uq.get("name")
            for uq in inspector.get_unique_constraints("notifications")
            if uq.get("name")
        }
        if UQ_NAME not in existing_uqs:
            with op.batch_alter_table("notifications", schema=None) as batch_op:
                batch_op.create_unique_constraint(
                    UQ_NAME,
                    ["scheme_code", "application_end_date"],
                )

    if "dairy_procurement_rates" in tables:
        conn.execute(
            sa.text(
                "UPDATE dairy_procurement_rates "
                "SET base_snf_pct = 8.5 "
                "WHERE LOWER(milk_type) LIKE '%cow%' AND base_snf_pct < 6.0"
            )
        )

    if "dairy_cache" in tables:
        conn.execute(sa.text("DELETE FROM dairy_cache WHERE cache_key LIKE 'rates:%'"))


def downgrade() -> None:
    """Drop uq_notifications_scheme_code_deadline if it exists."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "notifications" in set(inspector.get_table_names()):
        existing_uqs = {
            uq.get("name")
            for uq in inspector.get_unique_constraints("notifications")
            if uq.get("name")
        }
        if UQ_NAME in existing_uqs:
            with op.batch_alter_table("notifications", schema=None) as batch_op:
                batch_op.drop_constraint(UQ_NAME, type_="unique")
