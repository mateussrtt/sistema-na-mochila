from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.acesso import VE_FINANCEIRO
from app.core.empresas import resumo_das_empresas
from app.core.saldo import saldo_do_mes
from app.db.session import get_db
from app.routers.pendencias import listar as listar_pendencias
from app.schemas.resumo import (
    DespesasLeitura,
    EmAtrasoLeitura,
    EmpresasLeitura,
    RecebidoLeitura,
    ResumoDoMesLeitura,
)

# Só leitura: qualquer perfil do financeiro vê o resumo (a secretaria não)
router = APIRouter(prefix="/resumo", tags=["resumo"], dependencies=[VE_FINANCEIRO])

Banco = Annotated[Session, Depends(get_db)]


@router.get("", response_model=ResumoDoMesLeitura)
def consultar(db: Banco) -> ResumoDoMesLeitura:
    """O resumo do mês atual para a tela inicial: recebido, em atraso, despesas e saldo (RF23).

    Sem conta própria, para os números nunca destoarem das telas que os detalham:
    - recebido, despesas e saldo vêm do caixa do mês (`/caixa`), pela data em que o dinheiro
      entrou ou saiu e sem os lançamentos cancelados (RN10, RN12);
    - em atraso vem do painel de pendências (`/pendencias`), de todos os meses (RN07);
    - empresas vem da tela de cobrança dos padrinhos (`/cobrancas`), de todos os meses (RF32).
    """
    hoje = tempo.hoje()
    mes = hoje.replace(day=1)
    caixa = saldo_do_mes(db, mes)
    pendencias = listar_pendencias(db=db, mes=None).resumo
    empresas = resumo_das_empresas(db, hoje)
    return ResumoDoMesLeitura(
        mes=mes.strftime("%Y-%m"),
        recebido=RecebidoLeitura(total=caixa.entradas.total, quantidade=caixa.entradas.quantidade),
        em_atraso=EmAtrasoLeitura(
            total=pendencias.total_em_aberto,
            mensalidades=pendencias.mensalidades,
            alunos=pendencias.alunos,
            responsaveis=pendencias.responsaveis,
        ),
        despesas=DespesasLeitura(total=caixa.saidas.total, quantidade=caixa.saidas.quantidade),
        empresas=EmpresasLeitura(**asdict(empresas)),
        saldo=caixa.saldo,
    )
