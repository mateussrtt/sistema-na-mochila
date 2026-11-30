from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.acesso import LOGADO, PODE_EDITAR, VE_FINANCEIRO
from app.core.empresas import cobrancas_da_empresa
from app.db.session import get_db
from app.models import (
    Aluno,
    Matricula,
    Padrinho,
    SituacaoCobranca,
    SituacaoMatricula,
    StatusCobranca,
    emissao_atrasada,
    situacao_da_cobranca,
)
from app.schemas.comum import ID_MAXIMO, termo_de_busca
from app.schemas.padrinho import PadrinhoEntrada, PadrinhoLeitura
from app.schemas.relatorio_empresa import (
    AlunoApadrinhado,
    CobrancaDoRelatorio,
    EmpresaDoRelatorio,
    MesDoRelatorio,
    RelatorioDaEmpresa,
    TotaisDoRelatorio,
)

# Todas as rotas exigem login. As que alteram dados exigem perfil de operador ou administrador.
# A secretaria lista as empresas (para escolher a empresa na matrícula), mas não vê o relatório
router = APIRouter(prefix="/padrinhos", tags=["padrinhos"], dependencies=[LOGADO])

Banco = Annotated[Session, Depends(get_db)]
PadrinhoId = Annotated[int, Path(gt=0, le=ID_MAXIMO)]

CNPJ_REPETIDO = "Já existe um padrinho com este CNPJ"


def busca_padrinho(db: Session, padrinho_id: int) -> Padrinho:
    padrinho = db.get(Padrinho, padrinho_id)
    if padrinho is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Padrinho não encontrado")
    return padrinho


def com_alunos_apadrinhados(db: Session, padrinhos: list[Padrinho]) -> list[PadrinhoLeitura]:
    """Monta a resposta com quantos alunos ativos cada empresa apadrinha, numa consulta só."""
    contagem: dict[int, int] = {}
    if padrinhos:
        linhas = db.execute(
            select(Matricula.padrinho_id, func.count())
            .where(
                Matricula.padrinho_id.in_([p.id for p in padrinhos]),
                Matricula.situacao == SituacaoMatricula.ATIVA,
            )
            .group_by(Matricula.padrinho_id)
        )
        contagem = {padrinho_id: total for padrinho_id, total in linhas}
    return [
        PadrinhoLeitura.model_validate(p).model_copy(
            update={"alunos_apadrinhados": contagem.get(p.id, 0)}
        )
        for p in padrinhos
    ]


def exige_cnpj_livre(db: Session, cnpj: str | None, ignorar_id: int | None = None) -> None:
    """Recusa um CNPJ que já é de outro padrinho. Sem CNPJ, não há o que conferir."""
    if cnpj is None:
        return
    consulta = select(Padrinho.id).where(Padrinho.cnpj == cnpj)
    if ignorar_id is not None:
        consulta = consulta.where(Padrinho.id != ignorar_id)
    if db.scalar(consulta) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, CNPJ_REPETIDO)


def grava(db: Session) -> None:
    """Confirma a gravação. Dois pedidos ao mesmo tempo com o mesmo CNPJ viram 409, não 500.

    A conferência de `exige_cnpj_livre` acontece antes e é a que dá a mensagem no caso normal;
    esta cobre a corrida entre duas requisições, que só o índice único do banco consegue barrar.
    """
    try:
        db.commit()
    except IntegrityError as erro:
        db.rollback()
        if "uq_padrinhos_cnpj" in str(erro.orig):
            raise HTTPException(status.HTTP_409_CONFLICT, CNPJ_REPETIDO) from None
        raise


@router.get("", response_model=list[PadrinhoLeitura])
def listar(
    db: Banco,
    busca: str | None = None,
    situacao: Literal["ativos", "inativos", "todos"] = "ativos",
) -> list[PadrinhoLeitura]:
    """Lista os padrinhos em ordem alfabética. A busca procura no nome e no contato."""
    consulta = select(Padrinho).order_by(Padrinho.nome, Padrinho.id)
    if situacao != "todos":
        consulta = consulta.where(Padrinho.ativo.is_(situacao == "ativos"))
    termo = termo_de_busca(busca)
    if termo:
        # autoescape: "%" e "_" digitados na busca valem como texto, não como curinga do SQL
        consulta = consulta.where(
            or_(
                Padrinho.nome.icontains(termo, autoescape=True),
                Padrinho.contato.icontains(termo, autoescape=True),
            )
        )
    return com_alunos_apadrinhados(db, list(db.scalars(consulta)))


@router.post(
    "",
    response_model=PadrinhoLeitura,
    status_code=status.HTTP_201_CREATED,
    dependencies=[PODE_EDITAR],
)
def cadastrar(dados: PadrinhoEntrada, db: Banco) -> PadrinhoLeitura:
    exige_cnpj_livre(db, dados.cnpj)
    padrinho = Padrinho(**dados.model_dump())
    db.add(padrinho)
    grava(db)
    return com_alunos_apadrinhados(db, [padrinho])[0]


@router.get("/{padrinho_id}", response_model=PadrinhoLeitura)
def consultar(padrinho_id: PadrinhoId, db: Banco) -> PadrinhoLeitura:
    return com_alunos_apadrinhados(db, [busca_padrinho(db, padrinho_id)])[0]


ZERO = Decimal("0.00")
EM_ABERTO = (StatusCobranca.A_EMITIR, StatusCobranca.EMITIDA)


def totais(cobrancas) -> TotaisDoRelatorio:
    """Cobrado, pago, em aberto e cancelado de um conjunto de cobranças da empresa."""
    cobrado = pago = em_aberto = cancelado = ZERO
    for item in cobrancas:
        cobranca = item.cobranca
        if cobranca.status == StatusCobranca.CANCELADA:
            cancelado += cobranca.valor
            continue
        cobrado += cobranca.valor
        pago += item.valor_pago or ZERO
        if cobranca.status in EM_ABERTO:
            em_aberto += cobranca.valor
    return TotaisDoRelatorio(cobrado=cobrado, pago=pago, em_aberto=em_aberto, cancelado=cancelado)


@router.get(
    "/{padrinho_id}/relatorio", response_model=RelatorioDaEmpresa, dependencies=[VE_FINANCEIRO]
)
def relatorio(padrinho_id: PadrinhoId, db: Banco) -> RelatorioDaEmpresa:
    """O que foi cobrado e pago da empresa em cada mês e os alunos que ela apadrinha (RF32).

    Só leitura, para os perfis que já veem as cobranças (a secretaria não). Traz o nome dos
    alunos e os valores, sem contato, CNPJ nem outros dados pessoais (RN14). Vale também para
    a empresa inativa: o histórico continua consultável.
    """
    padrinho = busca_padrinho(db, padrinho_id)
    hoje = tempo.hoje()
    itens = cobrancas_da_empresa(db, padrinho.id)

    por_mes: dict = {}
    for item in itens:
        por_mes.setdefault(item.cobranca.competencia, []).append(item)

    meses = []
    for competencia, do_mes in por_mes.items():
        linhas = []
        for item in do_mes:
            cobranca = item.cobranca
            situacao = situacao_da_cobranca(cobranca.status, cobranca.data_vencimento, hoje)
            atrasada = situacao == SituacaoCobranca.ATRASADA
            linhas.append(
                CobrancaDoRelatorio(
                    id=cobranca.id,
                    situacao=situacao,
                    emissao_atrasada=emissao_atrasada(
                        cobranca.status, cobranca.limite_emissao, hoje
                    ),
                    valor=cobranca.valor,
                    alunos=item.alunos,
                    numero_nota=cobranca.numero_nota,
                    data_vencimento=cobranca.data_vencimento,
                    dias_em_atraso=(hoje - cobranca.data_vencimento).days if atrasada else 0,
                    valor_pago=item.valor_pago,
                    data_pagamento=item.data_pagamento,
                )
            )
        meses.append(
            MesDoRelatorio(**totais(do_mes).model_dump(), mes=competencia, cobrancas=linhas)
        )

    apadrinhados = db.execute(
        select(Matricula, Aluno)
        .join(Aluno, Matricula.aluno_id == Aluno.id)
        .where(Matricula.padrinho_id == padrinho.id, Matricula.situacao == SituacaoMatricula.ATIVA)
        .order_by(Aluno.nome, Matricula.id)
    )
    return RelatorioDaEmpresa(
        empresa=EmpresaDoRelatorio(id=padrinho.id, nome=padrinho.nome, ativo=padrinho.ativo),
        total=totais(itens),
        meses=meses,
        alunos_apadrinhados=[
            AlunoApadrinhado(
                aluno_id=aluno.id,
                nome=aluno.nome,
                matricula_id=matricula.id,
                data_inicio=matricula.data_inicio,
                valor_mensalidade=matricula.valor_mensalidade,
            )
            for matricula, aluno in apadrinhados
        ],
    )


@router.put("/{padrinho_id}", response_model=PadrinhoLeitura, dependencies=[PODE_EDITAR])
def editar(padrinho_id: PadrinhoId, dados: PadrinhoEntrada, db: Banco) -> PadrinhoLeitura:
    """Edita o padrinho. Para inativar ou reativar, envie "ativo": false ou true.

    O padrinho nunca é apagado: inativar só o tira das listas de quem está em atividade.
    """
    padrinho = busca_padrinho(db, padrinho_id)
    exige_cnpj_livre(db, dados.cnpj, ignorar_id=padrinho.id)
    for campo, valor in dados.model_dump().items():
        setattr(padrinho, campo, valor)
    grava(db)
    return com_alunos_apadrinhados(db, [padrinho])[0]
