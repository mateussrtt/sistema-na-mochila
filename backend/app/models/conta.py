from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.usuario import Usuario


class ContaBancaria(Base):
    """Uma conta da associação no banco, como a principal ou a que recebe mensalidades (RF33).

    Só serve para guardar o saldo informado. Uma conta inativa deixa de receber saldos novos, mas
    os que já foram informados continuam no histórico. Nada é apagado (RN12).

    `vigente_desde`: nos dias anteriores a ele a conta não é exigida e vale zero na soma, a não ser
    que alguém tenha informado o saldo dela naquele dia.
    """

    __tablename__ = "contas_bancarias"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(60))
    ativo: Mapped[bool] = mapped_column(server_default=true())
    # A conta só é exigida nos fechamentos a partir deste dia; antes dele conta como zero. As
    # contas que já existiam valem desde sempre, e a conta cadastrada depois vale desde o dia do
    # cadastro, para não furar a conferência dos meses anteriores
    vigente_desde: Mapped[date] = mapped_column(server_default=text("'2000-01-01'"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Duas contas com o mesmo nome (sem diferenciar maiúsculas de minúsculas) só confundiriam quem
# informa o saldo
Index("uq_contas_bancarias_nome", func.lower(ContaBancaria.nome), unique=True)


class SaldoBancario(Base):
    """O saldo que o banco mostrava numa conta, no fim de um dia, informado por uma pessoa (RF33).

    Não é um lançamento: não entra nas entradas, nas saídas nem no saldo do mês. Serve só para
    conferir se o dinheiro do banco bate com o que foi lançado no sistema.
    """

    __tablename__ = "saldos_bancarios"
    __table_args__ = (
        # Cada conta tem um saldo ativo por data. Para corrigir, o administrador cancela o errado e
        # a pessoa informa o certo (RN12)
        Index(
            "uq_saldos_bancarios_conta_data_ativo",
            "conta_id",
            "data_saldo",
            unique=True,
            postgresql_where=text("cancelado_em IS NULL"),
        ),
        # Cancelar exige o motivo, quem fez e quando, tudo junto (RF26, RN12)
        CheckConstraint(
            "(cancelado_em IS NULL AND motivo_cancelamento IS NULL AND cancelado_por_id IS NULL)"
            " OR (cancelado_em IS NOT NULL AND motivo_cancelamento IS NOT NULL"
            " AND cancelado_por_id IS NOT NULL)",
            name="cancelamento_completo",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conta_id: Mapped[int] = mapped_column(ForeignKey("contas_bancarias.id"), index=True)
    # Dia a que o saldo se refere (fim do dia). RN09: não pode ser no futuro
    data_saldo: Mapped[date] = mapped_column(index=True)
    # Pode ser zero ou negativo (conta no vermelho)
    valor: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    observacao: Mapped[str | None] = mapped_column(String(255))
    # Quem informou e quando (RF26)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Preenchidos só quando o administrador cancela (RN12, RN13)
    cancelado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_cancelamento: Mapped[str | None] = mapped_column(String(255))
    cancelado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))

    conta: Mapped[ContaBancaria] = relationship()
    criado_por: Mapped[Usuario] = relationship(foreign_keys=[criado_por_id])
    cancelado_por: Mapped[Usuario | None] = relationship(foreign_keys=[cancelado_por_id])
