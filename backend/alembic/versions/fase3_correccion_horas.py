"""correccion de horas y auditoria

Agrega las tablas de auditoria para corregir (y poder revertir) las horas de
las marcaciones afectadas por un desfase del reloj del biométrico.

No modifica datos existentes por si sola.

Revision ID: fase3_correccion_horas
Revises: fase2_sync_biometrico
Create Date: 2026-12-16 12:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fase3_correccion_horas'
down_revision: Union[str, None] = 'fase2_sync_biometrico'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tabla_existe(tabla: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return tabla in set(inspector.get_table_names())


def upgrade() -> None:
    if not _tabla_existe("correcciones_horas"):
        op.create_table(
            "correcciones_horas",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("fecha_desde", sa.DateTime(), nullable=False),
            sa.Column("fecha_hasta", sa.DateTime(), nullable=True),
            sa.Column("horas", sa.Integer(), nullable=False),
            sa.Column("cantidad", sa.Integer(), nullable=False),
            sa.Column("estado", sa.String(length=20), nullable=False),
            sa.Column("mensaje", sa.String(length=255), nullable=True),
            sa.Column("creado_el", sa.DateTime(), nullable=False),
            sa.Column("revertido_el", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_correcciones_horas_id"), "correcciones_horas", ["id"], unique=False)

    if not _tabla_existe("correcciones_horas_detalle"):
        op.create_table(
            "correcciones_horas_detalle",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("correccion_id", sa.Integer(), nullable=False),
            sa.Column("marcacion_id", sa.BigInteger(), nullable=False),
            sa.Column("user_id", sa.String(length=50), nullable=True),
            sa.Column("timestamp_original", sa.DateTime(), nullable=False),
            sa.Column("timestamp_corregido", sa.DateTime(), nullable=False),
            sa.Column("hash_deduplicacion", sa.String(length=64), nullable=True),
            sa.ForeignKeyConstraint(["correccion_id"], ["correcciones_horas.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_correcciones_horas_detalle_correccion_id"),
            "correcciones_horas_detalle",
            ["correccion_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_correcciones_horas_detalle_id"),
            "correcciones_horas_detalle",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_correcciones_horas_detalle_marcacion_id"),
            "correcciones_horas_detalle",
            ["marcacion_id"],
            unique=False,
        )


def downgrade() -> None:
    if _tabla_existe("correcciones_horas_detalle"):
        op.drop_table("correcciones_horas_detalle")
    if _tabla_existe("correcciones_horas"):
        op.drop_table("correcciones_horas")
