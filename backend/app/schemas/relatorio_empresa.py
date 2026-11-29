from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from app.models import SituacaoCobranca


class EmpresaDoRelatorio(BaseModel):
    """Só o necessário para identificar a empresa: sem telefone, e-mail nem CNPJ (RN14)."""

    id: int
    nome: str
    ativo: bool


class TotaisDoRelatorio(BaseModel):
    """Quanto foi cobrado e quanto foi pago. Cobrança cancelada não conta como cobrada."""

    cobrado: Decimal
    pago: Decimal
    # Notas a emitir, a vencer e atrasadas: o que a empresa ainda deve
    em_aberto: Decimal
    # Valor das cobranças canceladas, só para consulta
    cancelado: Decimal


class CobrancaDoRelatorio(BaseModel):
    id: int
    situacao: SituacaoCobranca
    emissao_atrasada: bool
    valor: Decimal
    alunos: int
    numero_nota: str | None
    data_vencimento: date
    dias_em_atraso: int
    # Do pagamento ativo; vazios enquanto a empresa não pagou
    valor_pago: Decimal | None
    data_pagamento: date | None


class MesDoRelatorio(TotaisDoRelatorio):
    """Um mês de cobranças da empresa. Pode ter mais de uma (nota complementar)."""

    mes: date
    cobrancas: list[CobrancaDoRelatorio]


class AlunoApadrinhado(BaseModel):
    """Aluno com matrícula ativa apadrinhada pela empresa: nome e o valor que ela paga."""

    aluno_id: int
    nome: str
    matricula_id: int
    data_inicio: date
    valor_mensalidade: Decimal


class RelatorioDaEmpresa(BaseModel):
    """O que foi cobrado e pago da empresa em cada mês e os alunos que ela apadrinha (RF32)."""

    empresa: EmpresaDoRelatorio
    total: TotaisDoRelatorio
    # Do mês mais recente para o mais antigo; só aparecem meses com cobrança
    meses: list[MesDoRelatorio]
    # Matrículas ativas, em ordem alfabética
    alunos_apadrinhados: list[AlunoApadrinhado]
