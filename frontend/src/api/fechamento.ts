import type { Situacao } from './cadastros'
import type { Cancelamento } from './cancelamento'
import { apiEnviar, apiGet } from './client'

/** Uma conta da associação no banco, como a principal ou a que recebe mensalidades */
export type ContaBancaria = {
  id: number
  nome: string
  ativo: boolean
  /** Dia (AAAA-MM-DD) a partir do qual a conta é exigida nos fechamentos; antes dele vale zero */
  vigente_desde: string
}

export type ContaEntrada = {
  nome: string
  ativo: boolean
}

/** O saldo de uma conta numa data, dentro de um fechamento. Valores vêm como texto ("150.00"). */
export type SaldoDaConta = {
  saldo_id: number
  conta_id: number
  conta: string
  valor: string
}

/** O que o caixa do sistema registrou entre dois fechamentos, pela data do dinheiro */
export type MovimentoDoPeriodo = {
  entradas: string
  saidas: string
  saldo: string
}

/**
 * O saldo do banco numa data (a soma das contas) comparado com o que o sistema esperava.
 * Esperado = saldo do fechamento anterior + entradas - saídas. Diferença = informado - esperado.
 */
export type Fechamento = {
  /** AAAA-MM-DD */
  data: string
  saldo_total: string
  contas: SaldoDaConta[]
  /** Vazios no primeiro fechamento, que é só o ponto de partida */
  anterior_data: string | null
  anterior_total: string | null
  movimento: MovimentoDoPeriodo | null
  esperado: string | null
  diferenca: string | null
  situacao: 'primeiro' | 'confere' | 'diferenca'
}

/** Uma data em que já foi informado o saldo de alguma conta, mas ainda não de todas */
export type Aguardando = {
  data: string
  informadas: SaldoDaConta[]
  faltam: { id: number; nome: string }[]
}

export type Conferencia = {
  /** Só as contas ativas */
  contas: ContaBancaria[]
  /** Do mais recente para o mais antigo */
  fechamentos: Fechamento[]
  aguardando: Aguardando[]
}

/** Um saldo informado por uma pessoa, como aparece na lista */
export type SaldoInformado = {
  id: number
  conta: ContaBancaria
  /** Dia a que o saldo se refere (AAAA-MM-DD) */
  data_saldo: string
  valor: string
  observacao: string | null
  /** Nome de quem informou */
  registrado_por: string
  registrado_em: string
  /** Saldo cancelado continua na lista, com o motivo, mas não entra nas conferências */
  cancelamento: Cancelamento | null
}

export type NovoSaldo = {
  conta_id: number
  data_saldo: string
  valor: string
  observacao: string
}

export function consultarConferencia(signal?: AbortSignal) {
  return apiGet<Conferencia>('/api/conferencia-bancaria', signal)
}

export function listarSaldos(signal?: AbortSignal) {
  return apiGet<SaldoInformado[]>('/api/saldos-bancarios', signal)
}

export function informarSaldo(dados: NovoSaldo) {
  return apiEnviar<SaldoInformado>('POST', '/api/saldos-bancarios', dados)
}

/** Só o administrador. O saldo continua na lista, marcado como cancelado (RN12). */
export function cancelarSaldo(id: number, motivo: string) {
  return apiEnviar<SaldoInformado>('PATCH', `/api/saldos-bancarios/${id}/cancelar`, { motivo })
}

export function listarContas(situacao: Situacao, signal?: AbortSignal) {
  const parametros = new URLSearchParams({ situacao })
  return apiGet<ContaBancaria[]>(`/api/contas-bancarias?${parametros}`, signal)
}

export function salvarConta(dados: ContaEntrada, id?: number) {
  return id === undefined
    ? apiEnviar<ContaBancaria>('POST', '/api/contas-bancarias', dados)
    : apiEnviar<ContaBancaria>('PUT', `/api/contas-bancarias/${id}`, dados)
}
