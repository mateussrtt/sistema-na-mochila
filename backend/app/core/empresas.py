"""O que as empresas padrinhas devem, para a tela inicial (RF23, RF32).

Mesma conta da tela "Cobrança de padrinhos": uma cobrança em aberto é a que está "a emitir" ou
"emitida" (ainda sem pagamento), de todos os meses, e as canceladas e as pagas nunca entram. As
regras de "atrasada" e de "emissão atrasada" são as de `models/cobranca.py`, para o número da
tela inicial nunca destoar da lista.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import (
    Cobranca,
    Mensalidade,
    PagamentoCobranca,
    SituacaoCobranca,
    StatusCobranca,
    emissao_atrasada,
    situacao_da_cobranca,
)

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class ResumoDasEmpresas:
    # Tudo o que as empresas ainda devem: notas a emitir, a vencer e atrasadas
    a_receber: Decimal
    cobrancas_em_aberto: int
    # Cobranças cuja nota ainda não foi emitida, e quantas já passaram do prazo da empresa
    a_emitir: Decimal
    notas_a_emitir: int
    notas_fora_do_prazo: int
    # Notas emitidas e não pagas depois do vencimento (RN07)
    em_atraso: Decimal
    cobrancas_em_atraso: int
    empresas_em_atraso: int


def resumo_das_empresas(db: Session, hoje: date) -> ResumoDasEmpresas:
    """Uma consulta só: são poucas linhas (uma cobrança por empresa e mês, só as abertas)."""
    abertas = db.execute(
        select(
            Cobranca.padrinho_id,
            Cobranca.status,
            Cobranca.valor,
            Cobranca.data_vencimento,
            Cobranca.limite_emissao,
        ).where(Cobranca.status.in_((StatusCobranca.A_EMITIR, StatusCobranca.EMITIDA)))
    ).all()

    a_receber = a_emitir = em_atraso = ZERO
    notas = fora_do_prazo = atrasadas = 0
    empresas_atrasadas: set[int] = set()
    for padrinho_id, status, valor, vencimento, limite in abertas:
        a_receber += valor
        if status == StatusCobranca.A_EMITIR:
            a_emitir += valor
            notas += 1
            fora_do_prazo += emissao_atrasada(status, limite, hoje)
        elif situacao_da_cobranca(status, vencimento, hoje) == SituacaoCobranca.ATRASADA:
            em_atraso += valor
            atrasadas += 1
            empresas_atrasadas.add(padrinho_id)
    return ResumoDasEmpresas(
        a_receber=a_receber,
        cobrancas_em_aberto=len(abertas),
        a_emitir=a_emitir,
        notas_a_emitir=notas,
        notas_fora_do_prazo=fora_do_prazo,
        em_atraso=em_atraso,
        cobrancas_em_atraso=atrasadas,
        empresas_em_atraso=len(empresas_atrasadas),
    )


@dataclass(frozen=True)
class CobrancaDaEmpresa:
    cobranca: Cobranca
    alunos: int
    valor_pago: Decimal | None
    data_pagamento: date | None


def cobrancas_da_empresa(db: Session, padrinho_id: int) -> list[CobrancaDaEmpresa]:
    """Todas as cobranças da empresa, da mais recente para a mais antiga, numa consulta só.

    Traz junto o pagamento ativo (um pagamento cancelado não conta, RF17) e quantos alunos a
    cobrança tem.
    """
    alunos = (
        select(func.count())
        .where(Mensalidade.cobranca_id == Cobranca.id)
        .correlate(Cobranca)
        .scalar_subquery()
    )
    linhas = db.execute(
        select(Cobranca, alunos, PagamentoCobranca.valor_pago, PagamentoCobranca.data_pagamento)
        .outerjoin(
            PagamentoCobranca,
            and_(
                PagamentoCobranca.cobranca_id == Cobranca.id,
                PagamentoCobranca.cancelado_em.is_(None),
            ),
        )
        .where(Cobranca.padrinho_id == padrinho_id)
        .order_by(Cobranca.competencia.desc(), Cobranca.id.desc())
    ).all()
    return [CobrancaDaEmpresa(*linha) for linha in linhas]
