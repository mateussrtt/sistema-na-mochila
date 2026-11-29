import { apiGet } from './client'

/** Quanto entrou ou saiu no mês e em quantos lançamentos */
export type TotalDoMes = {
  /** Vem como texto ("150.00") para não perder as casas decimais */
  total: string
  quantidade: number
}

/** As mensalidades em atraso de todos os meses, como no painel de pendências */
export type EmAtraso = {
  total: string
  mensalidades: number
  alunos: number
  responsaveis: number
}

/** O que as empresas padrinhas ainda devem, de todos os meses, como na tela de cobranças (RF32) */
export type Empresas = {
  /** Notas a emitir + a vencer + atrasadas */
  a_receber: string
  cobrancas_em_aberto: number
  /** Cobranças sem nota emitida */
  a_emitir: string
  notas_a_emitir: number
  /** Das notas a emitir, quantas já passaram do prazo combinado com a empresa */
  notas_fora_do_prazo: number
  /** Notas emitidas e não pagas depois do vencimento */
  em_atraso: string
  cobrancas_em_atraso: number
  empresas_em_atraso: number
}

/**
 * O resumo do mês atual para a tela inicial (RF23). São os mesmos números do caixa
 * (recebido, despesas e saldo) e do painel de pendências (em atraso).
 */
export type ResumoDoMes = {
  /** AAAA-MM */
  mes: string
  recebido: TotalDoMes
  em_atraso: EmAtraso
  despesas: TotalDoMes
  empresas: Empresas
  /** Pode ser negativo */
  saldo: string
}

export function consultarResumo(signal?: AbortSignal) {
  return apiGet<ResumoDoMes>('/api/resumo', signal)
}
