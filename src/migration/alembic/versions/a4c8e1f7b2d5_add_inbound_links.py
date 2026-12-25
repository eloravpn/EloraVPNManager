"""links of an inbound, filled from the inbound configs, and what x-ui last said

Revision ID: a4c8e1f7b2d5
Revises: b7d2f4a9c6e1
Create Date: 2026-12-25 12:00:00

"""

import logging

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a4c8e1f7b2d5"
down_revision = "b7d2f4a9c6e1"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.add_inbound_links")


def upgrade() -> None:
    op.create_table(
        "inbound_link",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "inbound_id",
            sa.Integer(),
            sa.ForeignKey("inbound.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("remark", sa.String(128), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
        sa.Column("domain", sa.String(128), nullable=True),
        sa.Column("host", sa.String(128), nullable=True),
        sa.Column("sni", sa.String(128), nullable=True),
        sa.Column("address", sa.String(128), nullable=True),
        sa.Column("path", sa.String(400), nullable=True),
        sa.Column("pbk", sa.String(400), nullable=True),
        sa.Column("sid", sa.String(400), nullable=True),
        sa.Column("spx", sa.String(400), nullable=True),
        sa.Column("alpn", sa.String(400), nullable=True),
        sa.Column("enable", sa.Boolean(), nullable=True),
        sa.Column("develop", sa.Boolean(), nullable=True),
        sa.Column("finger_print", sa.String(32), nullable=True),
        sa.Column("security", sa.String(32), nullable=True),
        sa.Column("network", sa.String(32), nullable=True),
        sa.Column("type", sa.String(32), nullable=True),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("modified_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_inbound_link_inbound_id", "inbound_link", ["inbound_id"])

    op.add_column("inbound", sa.Column("settings", sa.JSON(), nullable=True))
    op.add_column("inbound", sa.Column("missing_since", sa.DateTime(), nullable=True))
    op.add_column("inbound", sa.Column("other_protocol", sa.String(64), nullable=True))
    op.add_column("host", sa.Column("last_contact_at", sa.DateTime(), nullable=True))
    op.add_column("host", sa.Column("last_error", sa.String(255), nullable=True))

    # the old columns hold the names of the enum members, the new ones their values;
    # cast first: PostgreSQL has no lower() for an enum and refuses unknown names
    op.execute(
        "INSERT INTO inbound_link ("
        "inbound_id, remark, port, domain, host, sni, address, path, pbk, sid, spx, "
        "alpn, enable, develop, finger_print, security, network, type, pinned, "
        "created_at, modified_at) "
        "SELECT "
        "inbound_id, remark, port, domain, host, sni, address, path, pbk, sid, spx, "
        "alpn, enable, develop, "
        "CASE CAST(finger_print AS TEXT) WHEN 'default' THEN 'none' "
        "ELSE CAST(finger_print AS TEXT) END, "
        "CASE CAST(security AS TEXT) WHEN 'default' THEN 'tls' "
        "ELSE CAST(security AS TEXT) END, "
        "CAST(network AS TEXT), "
        "CASE CAST(type AS TEXT) WHEN 'default' THEN 'vless' "
        "ELSE lower(CAST(type AS TEXT)) END, "
        "true, created_at, modified_at "
        "FROM inbound_config WHERE inbound_id IS NOT NULL ORDER BY id"
    )
    left_out = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM inbound_config WHERE inbound_id IS NULL")
    )
    logger.info("%s inbound configs without an inbound were left out", left_out)


def downgrade() -> None:
    op.drop_table("inbound_link")
    with op.batch_alter_table("host") as batch:
        batch.drop_column("last_error")
        batch.drop_column("last_contact_at")
    with op.batch_alter_table("inbound") as batch:
        batch.drop_column("other_protocol")
        batch.drop_column("missing_since")
        batch.drop_column("settings")
