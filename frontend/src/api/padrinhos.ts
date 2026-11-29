import type { Situacao } from './cadastros'
import type { SituacaoCobranca } from './cobrancas'
import { apiEnviar, apiGet } from './client'

/** Empresa que paga as mensalidades de alunos apadrinhados */
export type Padrinho = {
  id: number
  nome: string
  /** Os 14 caracteres, sem máscara */
  cnpj: string | null
  /** Pessoa da empresa que combina e recebe a cobrança */
  contato: string | null
  /** Obrigatório: é por ele que se fala com a empresa */
  telefone: string
  /** Obrigatório */
  email: string
  /** Dia do mês em que a cobrança vence, de 1 a 28 */
  dia_vencimento: number
  /** Dia até o qual a nota deve ser emitida, se houver */
  emitir_ate_dia: number | null
  ativo: boolean
  /** Alunos com matrícula ativa apadrinhados por esta empresa */
  alunos_apadrinhados: number
}

export type PadrinhoEntrada = {
  nome: string
  cnpj: string
  contato: string
  telefone: string
  email: string
  dia_vencimento: number
  emitir_ate_dia: number | null
  ativo: boolean
}

export function listarPadrinhos(busca: string, situacao: Situacao, signal?: AbortSignal) {
  const parametros = new URLSearchParams({ busca, situacao })
  return apiGet<Padrinho[]>(`/api/padrinhos?${parametros}`, signal)
}

export function salvarPadrinho(dados: PadrinhoEntrada, id?: number) {
  return id === undefined
    ? apiEnviar<Padrinho>('POST', '/api/padrinhos', dados)
    : apiEnviar<Padrinho>('PUT', `/api/padrinhos/${id}`, dados)
}

export type TotaisDoRelatorio = {
  /** Valores como texto ("450.00") para não perder as casas decimais */
  cobrado: string
  pago: string
  /** Notas a emitir, a vencer e atrasadas: o que a empresa ainda deve */
  em_aberto: string
  /** Cobranças canceladas: não contam como cobradas */
  cancelado: string
}

export type CobrancaDoRelatorio = {
  id: number
  situacao: SituacaoCobranca
  emissao_atrasada: boolean
  valor: string
  alunos: number
  numero_nota: string | null
  data_vencimento: string
  dias_em_atraso: number
  valor_pago: string | null
  data_pagamento: string | null
}

export type MesDoRelatorio = TotaisDoRelatorio & {
  /** Sempre o dia 1 do mês (AAAA-MM-01) */
  mes: string
  /** Mais de uma quando entrou aluno depois da nota emitida (cobrança complementar) */
  cobrancas: CobrancaDoRelatorio[]
}

export type AlunoApadrinhado = {
  aluno_id: number
  nome: string
  matricula_id: number
  data_inicio: string
  valor_mensalidade: string
}

/** O que foi cobrado e pago de uma empresa em cada mês e os alunos que ela apadrinha (RF32) */
export type RelatorioDaEmpresa = {
  empresa: { id: number; nome: string; ativo: boolean }
  total: TotaisDoRelatorio
  /** Do mês mais recente para o mais antigo; só meses com cobrança */
  meses: MesDoRelatorio[]
  alunos_apadrinhados: AlunoApadrinhado[]
}

export function consultarRelatorioDaEmpresa(id: number, signal?: AbortSignal) {
  return apiGet<RelatorioDaEmpresa>(`/api/padrinhos/${id}/relatorio`, signal)
}
