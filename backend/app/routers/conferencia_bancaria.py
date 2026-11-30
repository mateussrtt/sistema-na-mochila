from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.acesso import LOGADO
from app.core.conferencia import conferencia
from app.db.session import get_db
from app.schemas.conta import ConferenciaLeitura

# Só leitura: qualquer perfil logado vê a conferência, como já vê o caixa
router = APIRouter(
    prefix="/conferencia-bancaria", tags=["conferência bancária"], dependencies=[LOGADO]
)

Banco = Annotated[Session, Depends(get_db)]


@router.get("", response_model=ConferenciaLeitura)
def consultar(db: Banco) -> ConferenciaLeitura:
    """Compara o saldo do banco, somando as contas, com o que o caixa do sistema registrou (RF33).

    Cada fechamento (data em que todas as contas ativas têm saldo) mostra o saldo anterior, o
    movimento do período, o saldo esperado, o saldo informado e a diferença. As datas em que falta
    informar alguma conta vêm em `aguardando`.
    """
    return ConferenciaLeitura.model_validate(conferencia(db))
