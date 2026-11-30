from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.acesso import SO_ADMIN, VE_FINANCEIRO
from app.db.session import get_db
from app.models import ContaBancaria
from app.schemas.comum import ID_MAXIMO
from app.schemas.conta import ContaEntrada, ContaLeitura

# Todas as rotas exigem login num perfil do financeiro: a secretaria não entra aqui.
# Só o administrador cria, renomeia e desativa as contas (RN13)
router = APIRouter(
    prefix="/contas-bancarias", tags=["contas bancárias"], dependencies=[VE_FINANCEIRO]
)

Banco = Annotated[Session, Depends(get_db)]
ContaId = Annotated[int, Path(gt=0, le=ID_MAXIMO)]

NOME_REPETIDO = "Já existe uma conta com este nome"


def busca_conta(db: Session, conta_id: int) -> ContaBancaria:
    conta = db.get(ContaBancaria, conta_id)
    if conta is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conta não encontrada")
    return conta


def exige_nome_livre(db: Session, nome: str, ignorar_id: int | None = None) -> None:
    """Recusa um nome que já é de outra conta, sem diferenciar maiúsculas de minúsculas."""
    consulta = select(ContaBancaria.id).where(func.lower(ContaBancaria.nome) == func.lower(nome))
    if ignorar_id is not None:
        consulta = consulta.where(ContaBancaria.id != ignorar_id)
    if db.scalar(consulta) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, NOME_REPETIDO)


def grava(db: Session) -> None:
    """Confirma a gravação. Dois pedidos ao mesmo tempo com o mesmo nome viram 409, não 500.

    A conferência de `exige_nome_livre` acontece antes e dá a mensagem no caso normal; esta cobre a
    corrida entre duas requisições, que só o índice único do banco consegue barrar.
    """
    try:
        db.commit()
    except IntegrityError as erro:
        db.rollback()
        if "uq_contas_bancarias_nome" in str(erro.orig):
            raise HTTPException(status.HTTP_409_CONFLICT, NOME_REPETIDO) from None
        raise


@router.get("", response_model=list[ContaLeitura])
def listar(
    db: Banco, situacao: Literal["ativos", "inativos", "todos"] = "ativos"
) -> list[ContaLeitura]:
    """Lista as contas em ordem de cadastro."""
    consulta = select(ContaBancaria).order_by(ContaBancaria.id)
    if situacao != "todos":
        consulta = consulta.where(ContaBancaria.ativo.is_(situacao == "ativos"))
    return [ContaLeitura.model_validate(c) for c in db.scalars(consulta)]


@router.post(
    "", response_model=ContaLeitura, status_code=status.HTTP_201_CREATED, dependencies=[SO_ADMIN]
)
def cadastrar(dados: ContaEntrada, db: Banco) -> ContaLeitura:
    exige_nome_livre(db, dados.nome)
    # Vale só de hoje em diante: nos dias anteriores ela conta como zero na conferência
    conta = ContaBancaria(**dados.model_dump(), vigente_desde=tempo.hoje())
    db.add(conta)
    grava(db)
    return ContaLeitura.model_validate(conta)


@router.get("/{conta_id}", response_model=ContaLeitura)
def consultar(conta_id: ContaId, db: Banco) -> ContaLeitura:
    return ContaLeitura.model_validate(busca_conta(db, conta_id))


@router.put("/{conta_id}", response_model=ContaLeitura, dependencies=[SO_ADMIN])
def editar(conta_id: ContaId, dados: ContaEntrada, db: Banco) -> ContaLeitura:
    """Edita a conta. Para desativar ou reativar, envie "ativo": false ou true.

    A conta nunca é apagada: desativar só a tira da lista de quem informa saldos. Os saldos que
    já foram informados continuam no histórico.
    """
    conta = busca_conta(db, conta_id)
    exige_nome_livre(db, dados.nome, ignorar_id=conta.id)
    for campo, valor in dados.model_dump().items():
        setattr(conta, campo, valor)
    grava(db)
    return ContaLeitura.model_validate(conta)
