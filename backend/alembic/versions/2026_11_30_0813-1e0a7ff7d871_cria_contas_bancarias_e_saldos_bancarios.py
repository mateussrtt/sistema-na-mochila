"""cria contas bancarias e saldos bancarios

Revision ID: 1e0a7ff7d871
Revises: 5fbbb205b1b5
Create Date: 2026-11-30 08:13:41.364622

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1e0a7ff7d871'
down_revision: Union[str, Sequence[str], None] = '5fbbb205b1b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Contas que já vêm cadastradas: a principal e a que recebe as mensalidades (RF33). O administrador
# pode renomear, trocar ou acrescentar contas depois
CONTAS_INICIAIS = [
    'Conta principal',
    'Conta de mensalidades',
]


def upgrade() -> None:
    """Upgrade schema."""
    contas = op.create_table('contas_bancarias',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nome', sa.String(length=60), nullable=False),
    sa.Column('ativo', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('vigente_desde', sa.Date(), server_default=sa.text("'2000-01-01'"), nullable=False),
    sa.Column('criado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('atualizado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contas_bancarias'))
    )
    op.create_index('uq_contas_bancarias_nome', 'contas_bancarias', [sa.literal_column('lower(nome)')], unique=True)
    op.create_table('saldos_bancarios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conta_id', sa.Integer(), nullable=False),
    sa.Column('data_saldo', sa.Date(), nullable=False),
    sa.Column('valor', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('observacao', sa.String(length=255), nullable=True),
    sa.Column('criado_por_id', sa.Integer(), nullable=False),
    sa.Column('criado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('cancelado_em', sa.DateTime(timezone=True), nullable=True),
    sa.Column('motivo_cancelamento', sa.String(length=255), nullable=True),
    sa.Column('cancelado_por_id', sa.Integer(), nullable=True),
    sa.CheckConstraint('(cancelado_em IS NULL AND motivo_cancelamento IS NULL AND cancelado_por_id IS NULL) OR (cancelado_em IS NOT NULL AND motivo_cancelamento IS NOT NULL AND cancelado_por_id IS NOT NULL)', name=op.f('ck_saldos_bancarios_cancelamento_completo')),
    sa.ForeignKeyConstraint(['cancelado_por_id'], ['usuarios.id'], name=op.f('fk_saldos_bancarios_cancelado_por_id_usuarios')),
    sa.ForeignKeyConstraint(['conta_id'], ['contas_bancarias.id'], name=op.f('fk_saldos_bancarios_conta_id_contas_bancarias')),
    sa.ForeignKeyConstraint(['criado_por_id'], ['usuarios.id'], name=op.f('fk_saldos_bancarios_criado_por_id_usuarios')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_saldos_bancarios'))
    )
    op.create_index(op.f('ix_saldos_bancarios_conta_id'), 'saldos_bancarios', ['conta_id'], unique=False)
    op.create_index(op.f('ix_saldos_bancarios_data_saldo'), 'saldos_bancarios', ['data_saldo'], unique=False)
    op.create_index('uq_saldos_bancarios_conta_data_ativo', 'saldos_bancarios', ['conta_id', 'data_saldo'], unique=True, postgresql_where=sa.text('cancelado_em IS NULL'))

    op.bulk_insert(contas, [{'nome': nome} for nome in CONTAS_INICIAIS])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_saldos_bancarios_conta_data_ativo', table_name='saldos_bancarios', postgresql_where=sa.text('cancelado_em IS NULL'))
    op.drop_index(op.f('ix_saldos_bancarios_data_saldo'), table_name='saldos_bancarios')
    op.drop_index(op.f('ix_saldos_bancarios_conta_id'), table_name='saldos_bancarios')
    op.drop_table('saldos_bancarios')
    op.drop_index('uq_contas_bancarias_nome', table_name='contas_bancarias')
    op.drop_table('contas_bancarias')
