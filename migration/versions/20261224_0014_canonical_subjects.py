"""Subject names: one spelling per subject, the one in the ``subjects`` table.

Questions and quizzes made before the generator learnt ``canonical_subject``
carry the subject in lower case ("fizika", "matematika"), so every query that
groups by it — the student's subject statistics among them — showed "fizika"
and "Fizika" as two subjects. Each value that matches a ``subjects.name`` case
and surrounding blanks aside is rewritten to that name. Values that match no
subject ("Geometriya", "Ona tili va adabiyot") are left as they are.

``duels.subject`` and ``solve_requests.subject`` are not touched: they hold the
lower-cased key on purpose.

Revision ID: 20261224_0014
Revises: 20261223_0013
Create Date: 2026-12-24
"""

from typing import Sequence

from alembic import op


revision: str = "20261224_0014"
down_revision: str | None = "20261223_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("questions", "quizzes"):
        op.execute(
            f"""
            UPDATE {table} AS t
               SET subject = s.name
              FROM subjects AS s
             WHERE lower(trim(t.subject)) = lower(trim(s.name))
               AND t.subject <> s.name
            """
        )


def downgrade() -> None:
    """The old spellings are not kept; reading is case-insensitive either way."""
