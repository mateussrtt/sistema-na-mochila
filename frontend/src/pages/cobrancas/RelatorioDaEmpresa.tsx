import { ArrowLeft, CalendarDays, Users } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'

import { NOME_DA_SITUACAO_COBRANCA } from '../../api/cobrancas'
import { ApiError } from '../../api/client'
import { consultarRelatorioDaEmpresa, type RelatorioDaEmpresa } from '../../api/padrinhos'
import { Carregando, FalhaAoCarregar, Vazio } from '../../components/EstadoLista'
import {
  formatarData,
  formatarMoeda,
  nomeDoMesComMaiuscula,
  plural,
} from '../../utils/formato'

/**
 * Relatório de uma empresa padrinha (RF32): o que foi cobrado e pago em cada mês e os alunos que
 * ela apadrinha hoje. Só leitura, para qualquer perfil logado.
 */
export default function RelatorioDaEmpresaPagina() {
  const { id } = useParams()
  const padrinhoId = Number(id)
  const idValido = Number.isInteger(padrinhoId) && padrinhoId > 0 && padrinhoId <= 2147483647

  const [relatorio, setRelatorio] = useState<RelatorioDaEmpresa | null>(null)
  const [naoExiste, setNaoExiste] = useState(false)
  const [falhou, setFalhou] = useState(false)
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    if (!idValido) return
    const controle = new AbortController()
    consultarRelatorioDaEmpresa(padrinhoId, controle.signal)
      .then((dados) => {
        setRelatorio(dados)
        setFalhou(false)
        setNaoExiste(false)
      })
      .catch((erro) => {
        if (controle.signal.aborted) return
        if (erro instanceof ApiError && erro.status === 404) setNaoExiste(true)
        else setFalhou(true)
      })
    return () => controle.abort()
  }, [idValido, padrinhoId, versao])

  const recarregar = useCallback(() => {
    setFalhou(false)
    setVersao((v) => v + 1)
  }, [])

  const atual = relatorio?.empresa.id === padrinhoId ? relatorio : null

  return (
    <section className="pagina">
      <Link to="/cobrancas" className="voltar">
        <ArrowLeft size={16} aria-hidden="true" />
        Cobrança de padrinhos
      </Link>
      <header className="pagina-cabecalho">
        <h1>{atual ? atual.empresa.nome : 'Relatório da empresa'}</h1>
        <p>
          O total das cobranças da empresa, quanto já foi pago e quanto falta em cada mês, e os alunos que ela apadrinha
          {atual && !atual.empresa.ativo && ' (empresa inativa)'}.
        </p>
      </header>

      {!idValido || naoExiste ? (
        <Vazio
          titulo="Empresa não encontrada"
          texto="Volte para a cobrança de padrinhos e escolha uma empresa da lista."
        />
      ) : falhou ? (
        <FalhaAoCarregar oQue="o relatório da empresa" aoTentar={recarregar} />
      ) : atual === null ? (
        <Carregando />
      ) : (
        <>
          <dl className="totais">
            <div>
              <dt>Total das cobranças</dt>
              <dd>{formatarMoeda(atual.total.cobrado)}</dd>
            </div>
            <div>
              <dt>Em aberto</dt>
              <dd>{formatarMoeda(atual.total.em_aberto)}</dd>
            </div>
            <div className="totais-pago">
              <dt>Pago</dt>
              <dd>{formatarMoeda(atual.total.pago)}</dd>
            </div>
            <div>
              <dt>Cancelado</dt>
              <dd>{formatarMoeda(atual.total.cancelado)}</dd>
            </div>
          </dl>

          <h2 className="subtitulo-pagina">Mês a mês</h2>
          {atual.meses.length === 0 ? (
            <Vazio
              titulo="Nenhuma cobrança ainda"
              texto="As cobranças da empresa aparecem quando as mensalidades do mês são geradas."
            />
          ) : (
            <ul className="lista">
              {atual.meses.map((mes) => (
                <li key={mes.mes} className="relatorio-mes">
                  <div className="relatorio-mes-topo">
                    <strong>
                      <CalendarDays size={15} aria-hidden="true" />
                      {nomeDoMesComMaiuscula(mes.mes.slice(0, 7))}
                    </strong>
                    <dl className="relatorio-mes-valores">
                      <div>
                        <dt>Total</dt>
                        <dd>{formatarMoeda(mes.cobrado)}</dd>
                      </div>
                      <div>
                        <dt>Em aberto</dt>
                        <dd>{formatarMoeda(mes.em_aberto)}</dd>
                      </div>
                      <div className="valor-pago">
                        <dt>Pago</dt>
                        <dd>{formatarMoeda(mes.pago)}</dd>
                      </div>
                    </dl>
                  </div>
                  <ul className="relatorio-cobrancas">
                    {mes.cobrancas.map((c) => (
                      <li key={c.id}>
                        <span className={`etiqueta etiqueta-${c.situacao}`}>
                          {NOME_DA_SITUACAO_COBRANCA[c.situacao]}
                        </span>
                        <span className="relatorio-detalhe">
                          {plural(c.alunos, 'aluno', 'alunos')} ·{' '}
                          {c.numero_nota ? `Nota ${c.numero_nota}` : 'Nota não emitida'}
                          {c.emissao_atrasada && ' (emissão atrasada)'}
                          {' · '}
                          {c.valor_pago !== null && c.data_pagamento
                            ? `pago em ${formatarData(c.data_pagamento)}`
                            : c.situacao === 'atrasada'
                              ? `venceu em ${formatarData(c.data_vencimento)} (${plural(c.dias_em_atraso, 'dia', 'dias')})`
                              : c.situacao === 'cancelada'
                                ? 'cancelada'
                                : c.situacao === 'a_emitir'
                                  ? `vencimento sugerido ${formatarData(c.data_vencimento)}`
                                  : `vence em ${formatarData(c.data_vencimento)}`}
                        </span>
                        {/* Com uma cobrança só, o valor já está nos totais do mês acima */}
                        {mes.cobrancas.length > 1 && (
                          <span className="relatorio-valor">
                            {formatarMoeda(c.valor_pago ?? c.valor)}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}

          <h2 className="subtitulo-pagina">
            <Users size={16} aria-hidden="true" />
            {plural(atual.alunos_apadrinhados.length, 'aluno apadrinhado', 'alunos apadrinhados')}
          </h2>
          {atual.alunos_apadrinhados.length === 0 ? (
            <Vazio
              titulo="Nenhum aluno apadrinhado agora"
              texto="Os alunos aparecem aqui enquanto a matrícula apadrinhada pela empresa estiver ativa."
            />
          ) : (
            <ul className="lista">
              {atual.alunos_apadrinhados.map((aluno) => (
                <li key={aluno.matricula_id} className="relatorio-aluno">
                  <span>
                    <strong>{aluno.nome}</strong>
                    <span className="relatorio-detalhe">
                      desde {formatarData(aluno.data_inicio)}
                    </span>
                  </span>
                  <span className="relatorio-valor">
                    {formatarMoeda(aluno.valor_mensalidade)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
