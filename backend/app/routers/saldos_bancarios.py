from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core import lancamentos
from app.core.acesso import PODE_EDITAR, SO_ADMIN, VE_FINANCEIRO, UsuarioLogado
from app.db.session import get_db
from app.models import ContaBancaria, SaldoBancario
from app.schemas.cancelamento import cancelamento_de
from app.schemas.comum import ID_MAXIMO
from app.schemas.conta import ContaLeitura, SaldoEntrada, SaldoLeitura
from app.schemas.mensalidade import MotivoEntrada

# Todas as rotas exigem login num perfil do financeiro: a secretaria não entra aqui.
# Informar o saldo exige operador ou administrador; cancelar, só o
# administrador (RN13). O saldo informado não é um lançamento: não entra no caixa (RF33)
router = APIRouter(
    prefix="/saldos-bancarios", tags=["saldos bancários"], dependencies=[VE_FINANCEIRO]
)

Banco = Annotated[Session, Depends(get_db)]

# Quantos saldos a lista devolve: os mais recentes
LIMITE_DA_LISTA = 200

SALDO_REPETIDO = (
    "Esta conta já tem um saldo informado nesta data. Se ele estiver errado, peça ao "
    "administrador para cancelá-lo e informe de novo."
)
NAO_ENCONTRADO = "Saldo não encontrado"
JA_CANCELADO = "Este saldo já está cancelado"


def para_leitura(saldo: SaldoBancario) -> SaldoLeitura:
    return SaldoLeitura(
        id=saldo.id,
        conta=ContaLeitura.model_validate(saldo.conta),
        data_saldo=saldo.data_saldo,
        valor=saldo.valor,
        observacao=saldo.observacao,
        registrado_por=saldo.criado_por.nome,
        registrado_em=saldo.criado_em,
        cancelamento=cancelamento_de(saldo),
    )


def erro_da_conta(mensagem: str) -> RequestValidationError:
    """Mesmo formato dos outros erros de validação: uma lista com o campo e a mensagem."""
    return RequestValidationError(
        [{"type": "value_error", "loc": ("body", "conta_id"), "msg": mensagem, "input": None}]
    )


def busca_conta_ativa(db: Session, conta_id: int) -> ContaBancaria:
    """A conta precisa existir e estar ativa. A linha fica travada para leitura até o fim:
    desativar a conta ao mesmo tempo não deixa passar um saldo novo nela.
    """
    conta = db.scalar(
        select(ContaBancaria).where(ContaBancaria.id == conta_id).with_for_update(read=True)
    )
    if conta is None:
        raise erro_da_conta("Conta não encontrada")
    if not conta.ativo:
        raise erro_da_conta("Conta inativa não recebe saldos. Reative a conta antes.")
    return conta


def saldo_ja_informado(db: Session, conta_id: int, data_saldo: date) -> bool:
    """A conta já tem um saldo ativo nesta data (um cancelado não conta)."""
    return (
        db.scalar(
            select(SaldoBancario.id).where(
                SaldoBancario.conta_id == conta_id,
                SaldoBancario.data_saldo == data_saldo,
                SaldoBancario.cancelado_em.is_(None),
            )
        )
        is not None
    )


@router.get("", response_model=list[SaldoLeitura])
def listar(
    db: Banco, conta_id: Annotated[int | None, Query(gt=0, le=ID_MAXIMO)] = None
) -> list[SaldoLeitura]:
    """Lista os saldos informados, do dia mais recente para o mais antigo.

    Os cancelados continuam na lista, com o motivo (RN12). Vêm no máximo os 200 mais recentes.
    """
    consulta = (
        select(SaldoBancario)
        .options(
            joinedload(SaldoBancario.conta),
            joinedload(SaldoBancario.criado_por),
            joinedload(SaldoBancario.cancelado_por),
        )
        .order_by(SaldoBancario.data_saldo.desc(), SaldoBancario.id.desc())
        .limit(LIMITE_DA_LISTA)
    )
    if conta_id is not None:
        consulta = consulta.where(SaldoBancario.conta_id == conta_id)
    return [para_leitura(s) for s in db.scalars(consulta)]


@router.post(
    "",
    response_model=SaldoLeitura,
    status_code=status.HTTP_201_CREATED,
    dependencies=[PODE_EDITAR],
)
def informar(dados: SaldoEntrada, db: Banco, usuario: UsuarioLogado) -> SaldoLeitura:
    """Informa o saldo que o banco mostra numa conta, no fim de um dia (RF33).

    Guarda quem informou e quando (RF26). Cada conta tem um saldo por data: informar de novo a
    mesma data é recusado, e a correção é o cancelamento com motivo pelo administrador (RN12).
    """
    conta = busca_conta_ativa(db, dados.conta_id)
    if saldo_ja_informado(db, conta.id, dados.data_saldo):
        raise HTTPException(status.HTTP_409_CONFLICT, SALDO_REPETIDO)
    saldo = SaldoBancario(
        conta_id=conta.id,
        data_saldo=dados.data_saldo,
        valor=dados.valor,
        observacao=dados.observacao,
        criado_por_id=usuario.id,
    )
    db.add(saldo)
    try:
        db.commit()
    except IntegrityError as erro:
        # Dois pedidos ao mesmo tempo para a mesma conta e data: só o índice único do banco barra
        db.rollback()
        if "uq_saldos_bancarios_conta_data_ativo" in str(erro.orig):
            raise HTTPException(status.HTTP_409_CONFLICT, SALDO_REPETIDO) from None
        raise
    return para_leitura(saldo)


@router.patch("/{saldo_id}/cancelar", response_model=SaldoLeitura, dependencies=[SO_ADMIN])
def cancelar(
    saldo_id: Annotated[int, Path(gt=0, le=ID_MAXIMO)],
    dados: MotivoEntrada,
    db: Banco,
    usuario: UsuarioLogado,
) -> SaldoLeitura:
    """Cancela o saldo informado errado, com o motivo (RN12, RN13). Nada é apagado: ele continua
    na lista, marcado como cancelado, e deixa de contar nas conferências.
    """
    saldo = lancamentos.travar(db, SaldoBancario, saldo_id, NAO_ENCONTRADO)
    if saldo.cancelado_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, JA_CANCELADO)
    lancamentos.marcar_cancelado(saldo, dados.motivo, usuario)
    db.commit()
    db.refresh(saldo)
    return para_leitura(saldo)
