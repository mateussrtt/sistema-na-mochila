"""Conferência do saldo do banco com o caixa do sistema (RF33).

A associação tem mais de uma conta, e cada pessoa informa o saldo da conta que acompanha. Um
**fechamento** é uma data em que todas as contas ativas têm saldo informado: o saldo do banco
naquele dia é a soma delas (uma transferência entre as contas não muda o total). Uma conta
cadastrada depois só é exigida a partir do dia do cadastro; nos dias anteriores ela vale zero.

Cada fechamento é comparado com o anterior:

    esperado = saldo do fechamento anterior + entradas - saídas do período
    diferença = saldo informado - esperado

Os saldos são de fim do dia, então o período vai do dia seguinte ao fechamento anterior até o dia
do fechamento, inclusive. As entradas e saídas são as do caixa (regime de caixa, RN10), sem os
lançamentos cancelados (RN12). O primeiro fechamento é só o ponto de partida.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.saldo import Movimento, saldo_por_dia, somar, somar_movimentos
from app.models import ContaBancaria, SaldoBancario

# Quantos fechamentos a tela mostra: os mais recentes
LIMITE_DE_FECHAMENTOS = 36
# E quantas datas esperando alguma conta: as mais recentes
LIMITE_DE_AGUARDANDO = 12

Situacao = Literal["primeiro", "confere", "diferenca"]


@dataclass(frozen=True)
class SaldoDaConta:
    saldo_id: int
    conta_id: int
    conta: str
    valor: Decimal
    # O dia a que o saldo se refere (não sai na resposta: o fechamento já traz a data)
    data: date


@dataclass(frozen=True)
class MovimentoDoPeriodo:
    entradas: Decimal
    saidas: Decimal
    saldo: Decimal


@dataclass(frozen=True)
class Fechamento:
    data: date
    saldo_total: Decimal
    contas: list[SaldoDaConta]
    anterior_data: date | None
    anterior_total: Decimal | None
    movimento: MovimentoDoPeriodo | None
    esperado: Decimal | None
    diferenca: Decimal | None
    situacao: Situacao


@dataclass(frozen=True)
class ContaQueFalta:
    id: int
    nome: str


@dataclass(frozen=True)
class Aguardando:
    data: date
    informadas: list[SaldoDaConta]
    faltam: list[ContaQueFalta]


@dataclass(frozen=True)
class Conferencia:
    contas: list[ContaBancaria]
    fechamentos: list[Fechamento]
    aguardando: list[Aguardando]


def montar(
    contas_ativas: list[ContaBancaria],
    saldos: list[SaldoDaConta],
    movimentos: dict[date, Movimento],
) -> tuple[list[Fechamento], list[Aguardando]]:
    """Monta os fechamentos e as datas que ainda esperam alguma conta. Função pura.

    `saldos` são só os ativos (não cancelados). `movimentos` tem o movimento do caixa de cada dia.
    """
    por_data: dict[date, list[SaldoDaConta]] = {}
    for saldo in saldos:
        por_data.setdefault(saldo.data, []).append(saldo)

    def exigidas_em(dia: date) -> list[ContaBancaria]:
        """As contas ativas que precisam ter saldo neste dia: uma conta cadastrada depois dele
        vale zero e não é exigida, senão cada conta nova furaria a conferência do passado."""
        return [c for c in contas_ativas if c.vigente_desde <= dia]

    def esta_completo(dia: date) -> bool:
        exigidas = {c.id for c in exigidas_em(dia)}
        return bool(exigidas) and exigidas <= {s.conta_id for s in por_data[dia]}

    completas = sorted(dia for dia in por_data if esta_completo(dia))

    fechamentos: list[Fechamento] = []
    totais: dict[date, Decimal] = {}
    for posicao, dia in enumerate(completas):
        do_dia = sorted(por_data[dia], key=lambda s: s.conta_id)
        total = somar(s.valor for s in do_dia)
        totais[dia] = total
        if posicao == 0:
            fechamentos.append(
                Fechamento(dia, total, do_dia, None, None, None, None, None, "primeiro")
            )
            continue
        anterior = completas[posicao - 1]
        periodo = somar_movimentos(m for d, m in movimentos.items() if anterior < d <= dia)
        esperado = somar([totais[anterior], periodo.saldo])
        diferenca = somar([total, -esperado])
        fechamentos.append(
            Fechamento(
                data=dia,
                saldo_total=total,
                contas=do_dia,
                anterior_data=anterior,
                anterior_total=totais[anterior],
                movimento=MovimentoDoPeriodo(
                    periodo.entradas.total, periodo.saidas.total, periodo.saldo
                ),
                esperado=esperado,
                diferenca=diferenca,
                situacao="confere" if diferenca == 0 else "diferenca",
            )
        )

    # Só interessam as datas incompletas a partir do primeiro fechamento: completar uma data no
    # meio refaz a comparação das vizinhas. As anteriores ao primeiro não seriam comparadas com
    # nada
    primeiro = completas[0] if completas else None
    aguardando: list[Aguardando] = []
    for dia, do_dia in sorted(por_data.items(), reverse=True):
        if dia in totais or (primeiro is not None and dia < primeiro):
            continue
        presentes = {s.conta_id for s in do_dia}
        faltam = [ContaQueFalta(c.id, c.nome) for c in exigidas_em(dia) if c.id not in presentes]
        if faltam:
            aguardando.append(Aguardando(dia, sorted(do_dia, key=lambda s: s.conta_id), faltam))
    fechamentos.reverse()
    return fechamentos[:LIMITE_DE_FECHAMENTOS], aguardando[:LIMITE_DE_AGUARDANDO]


def conferencia(db: Session) -> Conferencia:
    """A conferência de hoje: 2 consultas dos saldos e 4 do caixa, não importa o tamanho."""
    contas = list(db.scalars(select(ContaBancaria).order_by(ContaBancaria.id)))
    ativas = [c for c in contas if c.ativo]
    linhas = db.execute(
        select(SaldoBancario.id, SaldoBancario.data_saldo, ContaBancaria.id, ContaBancaria.nome)
        .add_columns(SaldoBancario.valor)
        .join(ContaBancaria, SaldoBancario.conta_id == ContaBancaria.id)
        .where(SaldoBancario.cancelado_em.is_(None))
        .order_by(SaldoBancario.data_saldo, ContaBancaria.id)
    ).all()
    saldos = [
        SaldoDaConta(saldo_id, conta_id, nome, valor, dia)
        for saldo_id, dia, conta_id, nome, valor in linhas
    ]
    movimentos: dict[date, Movimento] = {}
    if saldos:
        # Os saldos vêm em ordem de data: o período dos fechamentos vai do dia seguinte ao
        # primeiro saldo até o último, inclusive
        primeiro, ultimo = saldos[0].data, saldos[-1].data
        movimentos = saldo_por_dia(db, _dia_seguinte(primeiro), _dia_seguinte(ultimo))
    fechamentos, aguardando = montar(ativas, saldos, movimentos)
    return Conferencia(contas=ativas, fechamentos=fechamentos, aguardando=aguardando)


def _dia_seguinte(dia: date) -> date:
    return dia + timedelta(days=1)
