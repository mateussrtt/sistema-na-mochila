from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.core.acesso import LOGADO, PODE_CADASTRAR
from app.db.session import get_db
from app.models import Aluno, Bolsa, Matricula, Padrinho, SituacaoMatricula
from app.schemas.matricula import (
    ID_MAXIMO,
    MatriculaEncerramento,
    MatriculaEntrada,
    MatriculaLeitura,
)

# Todas as rotas exigem login. As que alteram dados exigem operador, administrador ou secretaria
router = APIRouter(prefix="/matriculas", tags=["matrículas"], dependencies=[LOGADO])

Banco = Annotated[Session, Depends(get_db)]
MatriculaId = Annotated[int, Path(gt=0, le=ID_MAXIMO)]

JA_MATRICULADO = "Este aluno já tem uma matrícula ativa"


def tem_matricula_ativa(db: Session, aluno_id: int) -> bool:
    return (
        db.scalar(
            select(Matricula.id).where(
                Matricula.aluno_id == aluno_id, Matricula.situacao == SituacaoMatricula.ATIVA
            )
        )
        is not None
    )


def busca_matricula(db: Session, matricula_id: int, bloquear: bool = False) -> Matricula:
    consulta = (
        select(Matricula)
        .where(Matricula.id == matricula_id)
        .options(joinedload(Matricula.aluno, innerjoin=True), joinedload(Matricula.padrinho))
    )
    if bloquear:
        # Trava a linha até o commit: dois encerramentos ao mesmo tempo não passam juntos
        consulta = consulta.with_for_update(of=Matricula).execution_options(populate_existing=True)
    matricula = db.scalars(consulta).first()
    if matricula is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrícula não encontrada")
    return matricula


def busca_padrinho_ativo(db: Session, padrinho_id: int | None) -> Padrinho | None:
    """Confere a empresa que vai apadrinhar. Sem empresa (outras bolsas), não há o que conferir.

    A linha fica travada para leitura até o fim: inativar o padrinho ao mesmo tempo espera, e
    assim nunca nasce uma matrícula apadrinhada por uma empresa já inativa.
    """
    if padrinho_id is None:
        return None
    padrinho = db.scalar(
        select(Padrinho).where(Padrinho.id == padrinho_id).with_for_update(read=True)
    )
    if padrinho is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Padrinho não encontrado")
    if not padrinho.ativo:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Padrinho inativo não pode apadrinhar. Reative o padrinho antes.",
        )
    return padrinho


@router.get("", response_model=list[MatriculaLeitura])
def listar(
    db: Banco,
    busca: str | None = None,
    situacao: Literal["ativas", "encerradas", "todas"] = "ativas",
    aluno_id: Annotated[int | None, Query(gt=0, le=ID_MAXIMO)] = None,
    so_bolsistas: bool = False,
    padrinho_id: Annotated[int | None, Query(gt=0, le=ID_MAXIMO)] = None,
) -> list[Matricula]:
    """Lista as matrículas em ordem alfabética pelo nome do aluno.

    A busca procura o texto no nome do aluno e no da empresa que o apadrinha. O filtro
    `padrinho_id` mostra só as matrículas apadrinhadas por aquela empresa.
    """
    consulta = (
        select(Matricula)
        .join(Matricula.aluno)
        .outerjoin(Matricula.padrinho)
        .options(contains_eager(Matricula.aluno), contains_eager(Matricula.padrinho))
        .order_by(Aluno.nome, Matricula.data_inicio.desc())
    )
    if situacao != "todas":
        esperada = SituacaoMatricula.ATIVA if situacao == "ativas" else SituacaoMatricula.ENCERRADA
        consulta = consulta.where(Matricula.situacao == esperada)
    if aluno_id is not None:
        consulta = consulta.where(Matricula.aluno_id == aluno_id)
    if so_bolsistas:
        consulta = consulta.where(Matricula.bolsa != Bolsa.NENHUMA)
    if padrinho_id is not None:
        consulta = consulta.where(Matricula.padrinho_id == padrinho_id)
    # O PostgreSQL não aceita o caractere nulo (\x00) em texto; ele é descartado
    termo = busca.replace("\x00", "").strip() if busca else ""
    if termo:
        # autoescape: "%" e "_" digitados na busca valem como texto, não como curinga do SQL
        consulta = consulta.where(
            or_(
                Aluno.nome.icontains(termo, autoescape=True),
                Padrinho.nome.icontains(termo, autoescape=True),
            )
        )
    return list(db.scalars(consulta))


@router.post(
    "",
    response_model=MatriculaLeitura,
    status_code=status.HTTP_201_CREATED,
    dependencies=[PODE_CADASTRAR],
)
def matricular(dados: MatriculaEntrada, db: Banco) -> Matricula:
    aluno = db.get(Aluno, dados.aluno_id)
    if aluno is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Aluno não encontrado")
    if not aluno.ativo:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Aluno inativo não pode ser matriculado. Reative o aluno antes.",
        )
    if tem_matricula_ativa(db, aluno.id):
        raise HTTPException(status.HTTP_409_CONFLICT, JA_MATRICULADO)

    padrinho = busca_padrinho_ativo(db, dados.padrinho_id)

    matricula = Matricula(
        aluno=aluno,
        padrinho=padrinho,
        data_inicio=dados.data_inicio,
        valor_mensalidade=dados.valor_mensalidade,
        bolsa=dados.bolsa,
    )
    db.add(matricula)
    try:
        db.commit()
    except IntegrityError:
        # Duas requisições ao mesmo tempo: a checagem acima passou nas duas, mas o índice
        # único do banco só deixa uma matrícula ativa por aluno
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, JA_MATRICULADO) from None
    return matricula


@router.get("/{matricula_id}", response_model=MatriculaLeitura)
def consultar(matricula_id: MatriculaId, db: Banco) -> Matricula:
    return busca_matricula(db, matricula_id)


@router.patch(
    "/{matricula_id}/encerrar", response_model=MatriculaLeitura, dependencies=[PODE_CADASTRAR]
)
def encerrar(matricula_id: MatriculaId, dados: MatriculaEncerramento, db: Banco) -> Matricula:
    """Encerra a matrícula. Nada é apagado: o histórico financeiro continua."""
    matricula = busca_matricula(db, matricula_id, bloquear=True)
    if matricula.situacao != SituacaoMatricula.ATIVA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta matrícula já está encerrada")
    if dados.data_encerramento < matricula.data_inicio:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A data de encerramento não pode ser antes do início da matrícula",
        )
    matricula.situacao = SituacaoMatricula.ENCERRADA
    matricula.data_encerramento = dados.data_encerramento
    db.commit()
    return matricula
