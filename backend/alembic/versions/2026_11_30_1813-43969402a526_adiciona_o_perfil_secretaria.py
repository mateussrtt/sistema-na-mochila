"""adiciona o perfil secretaria

Revision ID: 43969402a526
Revises: 1e0a7ff7d871
Create Date: 2026-11-30 18:13:17.008411

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '43969402a526'
down_revision: Union[str, Sequence[str], None] = '1e0a7ff7d871'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# O perfil é guardado como texto, com uma regra no banco que só aceita os perfis conhecidos.
# Para aceitar o novo, a regra é trocada por outra com a lista nova
REGRA = op.f("ck_usuarios_perfil")
ANTES = "'administrador', 'operador', 'consulta'"
DEPOIS = "'administrador', 'operador', 'consulta', 'secretaria'"


def upgrade() -> None:
    op.drop_constraint(REGRA, "usuarios", type_="check")
    op.create_check_constraint(REGRA, "usuarios", f"perfil IN ({DEPOIS})")


def downgrade() -> None:
    # Não dá para voltar enquanto existir usuário com o perfil novo: o banco recusa, e nada muda
    op.drop_constraint(REGRA, "usuarios", type_="check")
    op.create_check_constraint(REGRA, "usuarios", f"perfil IN ({ANTES})")
