from decimal import Decimal

from pydantic import BaseModel


class RecebidoLeitura(BaseModel):
    """O dinheiro que entrou no mês e em quantos lançamentos."""

    total: Decimal
    quantidade: int


class DespesasLeitura(BaseModel):
    """O dinheiro que saiu no mês e em quantos lançamentos."""

    total: Decimal
    quantidade: int


class EmAtrasoLeitura(BaseModel):
    """As mensalidades em atraso de todos os meses, como no painel de pendências."""

    total: Decimal
    mensalidades: int
    alunos: int
    responsaveis: int


class EmpresasLeitura(BaseModel):
    """O que as empresas padrinhas ainda devem, de todos os meses, como na tela de cobranças."""

    # Notas a emitir + a vencer + atrasadas
    a_receber: Decimal
    cobrancas_em_aberto: int
    # Cobranças sem nota emitida; `notas_fora_do_prazo` já passaram do prazo da empresa
    a_emitir: Decimal
    notas_a_emitir: int
    notas_fora_do_prazo: int
    # Notas emitidas e não pagas depois do vencimento
    em_atraso: Decimal
    cobrancas_em_atraso: int
    empresas_em_atraso: int


class ResumoDoMesLeitura(BaseModel):
    """O resumo do mês atual para a tela inicial (RF23).

    Os números não têm conta própria: `recebido`, `despesas` e `saldo` são os do caixa do mês,
    e `em_atraso` é o resumo do painel de pendências. `empresas` é a conta da tela de cobrança
    dos padrinhos (RF32): as mensalidades dos apadrinhados não entram em `em_atraso`.
    """

    # AAAA-MM
    mes: str
    recebido: RecebidoLeitura
    em_atraso: EmAtrasoLeitura
    despesas: DespesasLeitura
    empresas: EmpresasLeitura
    # Pode ser negativo
    saldo: Decimal
