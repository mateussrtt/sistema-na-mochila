from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.core import tempo
from app.schemas.cancelamento import CancelamentoLeitura
from app.schemas.comum import ID_MAXIMO, conferir_saldo, ler_dinheiro, texto_valido
from app.schemas.despesa import texto_com_tamanho, texto_obrigatorio
from app.schemas.matricula import exige_data
from app.schemas.mensalidade import PRIMEIRO_MES_ACEITO

NOME_MINIMO = 2
NOME_MAXIMO = 60
OBSERVACAO_MAXIMA = 255


class ContaEntrada(BaseModel):
    """Dados enviados para cadastrar ou editar uma conta bancária (RF33)."""

    nome: str
    ativo: bool = True

    @model_validator(mode="before")
    @classmethod
    def nome_ausente_vira_vazio(cls, dados: object) -> object:
        # O campo continua obrigatório (e assim sai no OpenAPI). Isto só faz o campo que nem veio
        # no corpo cair na mesma mensagem em português do campo em branco
        if isinstance(dados, dict):
            return {"nome": None} | dados
        return dados

    @field_validator("nome", mode="before")
    @classmethod
    def exige_nome(cls, valor: object) -> object:
        return texto_obrigatorio(valor, "Informe o nome da conta")

    @field_validator("nome")
    @classmethod
    def nome_limpo(cls, valor: str) -> str:
        return texto_com_tamanho(valor, NOME_MINIMO, NOME_MAXIMO, "O nome da conta")

    @field_validator("ativo", mode="before")
    @classmethod
    def ativo_e_verdadeiro_ou_falso(cls, valor: object) -> object:
        # O padrão do pydantic aceita 0, 1 e textos como "no": aqui só vale true ou false, para um
        # valor torto não desativar a conta sem querer
        if not isinstance(valor, bool):
            raise ValueError("Informe verdadeiro ou falso")
        return valor


class ContaLeitura(BaseModel):
    """Conta bancária como a API devolve."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    ativo: bool
    vigente_desde: date


class SaldoEntrada(BaseModel):
    """Dados enviados para informar o saldo de uma conta numa data (RF33)."""

    conta_id: int
    data_saldo: date
    valor: Decimal
    observacao: str | None = None

    @model_validator(mode="before")
    @classmethod
    def ausentes_viram_vazios(cls, dados: object) -> object:
        # Os campos continuam obrigatórios (e assim saem no OpenAPI). Isto só faz o campo que nem
        # veio no corpo cair na mesma mensagem em português do campo em branco
        if isinstance(dados, dict):
            return dict.fromkeys(("conta_id", "data_saldo", "valor")) | dados
        return dados

    @field_validator("conta_id", mode="before")
    @classmethod
    def exige_conta(cls, valor: object) -> object:
        # Em Python, True vale 1: não pode valer como id
        if valor is None or isinstance(valor, bool):
            raise ValueError("Escolha a conta")
        if isinstance(valor, str) and not valor.strip():
            raise ValueError("Escolha a conta")
        return valor

    @field_validator("conta_id")
    @classmethod
    def conta_possivel(cls, valor: int) -> int:
        if not 0 < valor <= ID_MAXIMO:
            raise ValueError("Escolha a conta")
        return valor

    @field_validator("data_saldo", mode="before")
    @classmethod
    def exige_data_do_saldo(cls, valor: object) -> object:
        return exige_data(valor, "Informe a data do saldo")

    @field_validator("data_saldo")
    @classmethod
    def data_possivel(cls, valor: date) -> date:
        # RN09: o saldo é de um dia que já passou ou é hoje
        if valor > tempo.hoje():
            raise ValueError("A data do saldo não pode ser no futuro")
        if valor < PRIMEIRO_MES_ACEITO:
            raise ValueError("Essa data é antiga demais")
        return valor

    @field_validator("valor", mode="before")
    @classmethod
    def le_valor(cls, valor: object) -> object:
        return ler_dinheiro(valor, "Informe o saldo da conta")

    @field_validator("valor")
    @classmethod
    def valor_possivel(cls, valor: Decimal) -> Decimal:
        return conferir_saldo(valor, "O saldo")

    @field_validator("observacao", mode="before")
    @classmethod
    def observacao_vazia_vira_nula(cls, valor: object) -> object:
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            return None
        return valor

    @field_validator("observacao")
    @classmethod
    def observacao_limpa(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        texto = " ".join(texto_valido(valor).split())
        if len(texto) > OBSERVACAO_MAXIMA:
            raise ValueError(f"Use no máximo {OBSERVACAO_MAXIMA} caracteres na observação")
        return texto


class SaldoLeitura(BaseModel):
    """Saldo informado como a API devolve, com quem informou (RF26)."""

    id: int
    conta: ContaLeitura
    data_saldo: date
    valor: Decimal
    observacao: str | None
    registrado_por: str
    registrado_em: datetime
    # Saldo cancelado continua na lista, com o motivo, mas não entra nas conferências (RN12)
    cancelamento: CancelamentoLeitura | None = None


class SaldoDaConta(BaseModel):
    """O saldo de uma conta numa data, dentro de um fechamento."""

    model_config = ConfigDict(from_attributes=True)

    saldo_id: int
    conta_id: int
    conta: str
    valor: Decimal


class MovimentoDoPeriodo(BaseModel):
    """O que o sistema registrou entre dois fechamentos, pela data do dinheiro (RN10)."""

    model_config = ConfigDict(from_attributes=True)

    entradas: Decimal
    saidas: Decimal
    saldo: Decimal


class FechamentoLeitura(BaseModel):
    """O saldo do banco numa data comparado com o que o sistema esperava (RF33).

    Esperado = saldo do fechamento anterior + entradas - saídas do período. A diferença é o que o
    banco mostra a mais (positiva) ou a menos (negativa) do que o sistema esperava.
    """

    model_config = ConfigDict(from_attributes=True)

    data: date
    # Soma dos saldos de todas as contas nesta data
    saldo_total: Decimal
    contas: list[SaldoDaConta]
    # Vazios no primeiro fechamento, que é só o ponto de partida
    anterior_data: date | None
    anterior_total: Decimal | None
    movimento: MovimentoDoPeriodo | None
    esperado: Decimal | None
    diferenca: Decimal | None
    situacao: Literal["primeiro", "confere", "diferenca"]


class ContaQueFalta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str


class AguardandoLeitura(BaseModel):
    """Uma data em que já foi informado o saldo de alguma conta, mas ainda não de todas."""

    model_config = ConfigDict(from_attributes=True)

    data: date
    informadas: list[SaldoDaConta]
    faltam: list[ContaQueFalta]


class ConferenciaLeitura(BaseModel):
    """A conferência do saldo do banco com o caixa do sistema (RF33).

    Um fechamento só existe quando todas as contas ativas têm saldo na mesma data. Os saldos são
    do fim do dia, então o período de um fechamento começa no dia seguinte ao do anterior.
    """

    model_config = ConfigDict(from_attributes=True)

    contas: list[ContaLeitura]
    # Do mais recente para o mais antigo
    fechamentos: list[FechamentoLeitura]
    aguardando: list[AguardandoLeitura]
