"""replace the custom asset risk formula with standard CVSS / KEV data

Assets: risk_score / risk_level (a team-made weighted formula) are replaced by
highest_cvss, highest_severity and known_exploited_count, filled in here from
each asset's stored vulnerabilities.

Vulnerabilities: adds the CVSS vectors, CWE and CISA KEV date from the NVD
record. Rows stored before this migration get them on their next scan.

Revision ID: 3f1c2a9b7d40
Revises: e9fc86b7083c
Create Date: 2026-12-19 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3f1c2a9b7d40"
down_revision: Union[str, Sequence[str], None] = "e9fc86b7083c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEVERITY_RANK = """
    CASE UPPER(v.severity)
        WHEN 'CRITICAL' THEN 4 WHEN 'HIGH' THEN 3
        WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 1 ELSE 0
    END
"""


def upgrade() -> None:
    with op.batch_alter_table("vulnerabilities") as batch:
        batch.add_column(sa.Column("cvss3_vector", sa.String(), nullable=True))
        batch.add_column(sa.Column("cvss2_vector", sa.String(), nullable=True))
        batch.add_column(sa.Column("cwe_id", sa.String(), nullable=True))
        batch.add_column(sa.Column("kev_date_added", sa.String(), nullable=True))

    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("highest_cvss", sa.Float(), nullable=True))
        batch.add_column(sa.Column("highest_severity", sa.String(), nullable=True))
        batch.add_column(sa.Column("known_exploited_count", sa.Integer(), nullable=True))

    op.execute(f"""
        UPDATE assets SET
            highest_cvss = (
                SELECT MAX(v.cvss_score) FROM vulnerabilities v WHERE v.asset_id = assets.id
            ),
            highest_severity = (
                SELECT CASE MAX({SEVERITY_RANK})
                    WHEN 4 THEN 'CRITICAL' WHEN 3 THEN 'HIGH'
                    WHEN 2 THEN 'MEDIUM' WHEN 1 THEN 'LOW' ELSE 'NONE'
                END
                FROM vulnerabilities v WHERE v.asset_id = assets.id
            ),
            known_exploited_count = 0
    """)
    op.execute("UPDATE assets SET highest_severity = 'NONE' WHERE highest_severity IS NULL")

    with op.batch_alter_table("assets") as batch:
        batch.drop_column("risk_score")
        batch.drop_column("risk_level")


def downgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("risk_score", sa.Float(), nullable=True))
        batch.add_column(sa.Column("risk_level", sa.String(), nullable=True))
        batch.drop_column("highest_cvss")
        batch.drop_column("highest_severity")
        batch.drop_column("known_exploited_count")

    with op.batch_alter_table("vulnerabilities") as batch:
        batch.drop_column("cvss3_vector")
        batch.drop_column("cvss2_vector")
        batch.drop_column("cwe_id")
        batch.drop_column("kev_date_added")
