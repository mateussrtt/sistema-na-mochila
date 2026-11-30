import { CircleAlert, CircleCheck, Landmark, Plus } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import {
  consultarConferencia,
  listarContas,
  listarSaldos,
  cancelarSaldo,
  type Aguardando,
  type Conferencia,
  type ContaBancaria,
  type Fechamento as FechamentoDoBanco,
  type SaldoInformado,
} from '../../api/fechamento'
import Aviso from '../../components/Aviso'
import { Carregando, FalhaAoCarregar, Vazio } from '../../components/EstadoLista'
import FormMotivo from '../../components/FormMotivo'
import Gaveta from '../../components/Gaveta'
import { useSessao } from '../../sessao/contexto'
import {
  formatarData,
  formatarDataHora,
  formatarDiferenca,
  formatarMoeda,
  plural,
} from '../../utils/formato'
import ContasBancarias from './ContasBancarias'
import FormSaldo from './FormSaldo'

type Formulario = { aberto: boolean; inicial?: { data: string; contaId: number } }

/** O dia seguinte a uma data AAAA-MM-DD: o período de um fechamento começa nele */
function diaSeguinte(iso: string): string {
  const [ano, mes, dia] = iso.split('-').map(Number)
  return new Date(Date.UTC(ano, mes - 1, dia + 1)).toISOString().slice(0, 10)
}

function textoDaDiferenca(diferenca: number): string {
  const valor = formatarMoeda(Math.abs(diferenca))
  if (diferenca > 0) return `O banco tem ${valor} a mais do que o sistema esperava.`
  return (
    `O banco tem ${valor} a menos do que o sistema esperava. ` +
    'Confira se falta lançar alguma despesa (tarifas, por exemplo) ou algum pagamento.'
  )
}

/** A conta do fechamento: do saldo anterior ao saldo esperado, e a diferença com o banco */
function Livro({ fechamento }: { fechamento: FechamentoDoBanco }) {
  const { movimento, anterior_data: anteriorData } = fechamento
  const contas = (
    <ul className="livro-contas" aria-label="Saldo de cada conta">
      {fechamento.contas.map((c) => (
        <li key={c.saldo_id}>
          <span>{c.conta}</span>
          <span>{formatarMoeda(c.valor)}</span>
        </li>
      ))}
    </ul>
  )

  if (fechamento.situacao === 'primeiro' || !movimento || !anteriorData) {
    return (
      <div className="livro">
        <dl>
          <div className="livro-linha livro-total">
            <dt>Saldo no banco (soma das contas)</dt>
            <dd>{formatarMoeda(fechamento.saldo_total)}</dd>
          </div>
        </dl>
        {contas}
        <p className="nota">
          Este é o primeiro fechamento, o ponto de partida. A partir do próximo, o sistema compara
          o saldo do banco com as entradas e saídas do período.
        </p>
      </div>
    )
  }

  const diferenca = Number(fechamento.diferenca)
  return (
    <div className="livro">
      <p className="livro-periodo">
        Período: {formatarData(diaSeguinte(anteriorData))} a {formatarData(fechamento.data)}
      </p>
      <dl>
        <div className="livro-linha">
          <dt>Saldo do banco em {formatarData(anteriorData)}</dt>
          <dd>{formatarMoeda(fechamento.anterior_total ?? 0)}</dd>
        </div>
        <div className="livro-linha">
          <dt>Entradas no período</dt>
          <dd>{formatarMoeda(movimento.entradas)}</dd>
        </div>
        <div className="livro-linha">
          <dt>Saídas no período</dt>
          <dd>{formatarMoeda(movimento.saidas)}</dd>
        </div>
        <div className="livro-linha livro-total">
          <dt>Saldo esperado no banco</dt>
          <dd>{formatarMoeda(fechamento.esperado ?? 0)}</dd>
        </div>
        <div className="livro-linha livro-total">
          <dt>Saldo informado do banco (soma das contas)</dt>
          <dd>{formatarMoeda(fechamento.saldo_total)}</dd>
        </div>
      </dl>
      {contas}
      {fechamento.situacao === 'confere' ? (
        <p className="livro-resultado livro-confere" role="status">
          <CircleCheck size={20} aria-hidden="true" />
          <span>
            <strong>Confere.</strong> O saldo do banco bate com as entradas e saídas do sistema.
          </span>
        </p>
      ) : (
        <p className="livro-resultado livro-diferenca" role="status">
          <CircleAlert size={20} aria-hidden="true" />
          <span>
            <strong>Diferença de {formatarDiferenca(diferenca)}.</strong> {textoDaDiferenca(diferenca)}
          </span>
        </p>
      )}
      <p className="nota">
        Resultado do período no sistema: {formatarDiferenca(movimento.saldo)} (entradas menos
        saídas, pela data em que o dinheiro entrou ou saiu).
      </p>
    </div>
  )
}

function Etiqueta({ fechamento }: { fechamento: FechamentoDoBanco }) {
  if (fechamento.situacao === 'primeiro') return <span className="etiqueta">Ponto de partida</span>
  if (fechamento.situacao === 'confere') {
    return <span className="etiqueta etiqueta-paga">Confere</span>
  }
  return (
    <span className="etiqueta etiqueta-atrasada">
      Diferença {formatarDiferenca(fechamento.diferenca ?? 0)}
    </span>
  )
}

export default function FechamentoDeContas() {
  const { podeEditar, ehAdmin } = useSessao()
  const [conferencia, setConferencia] = useState<Conferencia | null>(null)
  const [saldos, setSaldos] = useState<SaldoInformado[] | null>(null)
  const [todasContas, setTodasContas] = useState<ContaBancaria[] | null>(null)
  const [falhou, setFalhou] = useState(false)
  const [versao, setVersao] = useState(0)
  const [versaoContas, setVersaoContas] = useState(0)
  const [formulario, setFormulario] = useState<Formulario>({ aberto: false })
  const [gerenciando, setGerenciando] = useState(false)
  const [cancelando, setCancelando] = useState<SaldoInformado | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)

  useEffect(() => {
    const controle = new AbortController()
    Promise.all([consultarConferencia(controle.signal), listarSaldos(controle.signal)])
      .then(([dados, lista]) => {
        setConferencia(dados)
        setSaldos(lista)
        setFalhou(false)
      })
      .catch(() => {
        if (!controle.signal.aborted) setFalhou(true)
      })
    return () => controle.abort()
  }, [versao])

  // As contas (ativas e inativas) só são buscadas quando o administrador abre a gaveta
  useEffect(() => {
    if (!gerenciando) return
    const controle = new AbortController()
    listarContas('todos', controle.signal)
      .then(setTodasContas)
      .catch(() => {
        if (!controle.signal.aborted) setTodasContas([])
      })
    return () => controle.abort()
  }, [gerenciando, versaoContas])

  const recarregar = useCallback(() => {
    setFalhou(false)
    setVersao((v) => v + 1)
  }, [])
  const fecharAviso = useCallback(() => setAviso(null), [])

  function aoInformar(mensagem: string) {
    setFormulario({ aberto: false })
    setAviso(mensagem)
    recarregar()
  }

  function aoMudarContas(mensagem: string) {
    setAviso(mensagem)
    setVersaoContas((v) => v + 1)
    // Uma conta nova ou desativada muda quem precisa informar o saldo
    recarregar()
  }

  async function cancelar(saldo: SaldoInformado, motivo: string) {
    await cancelarSaldo(saldo.id, motivo)
    setCancelando(null)
    setAviso('Saldo cancelado')
    recarregar()
  }

  const ativas = conferencia?.contas ?? []
  const botaoInformar = podeEditar && (
    <button
      type="button"
      className="botao botao-principal botao-com-icone"
      disabled={conferencia === null}
      onClick={() => setFormulario({ aberto: true })}
    >
      <Plus size={18} aria-hidden="true" />
      Informar saldo
    </button>
  )

  function aguardando(item: Aguardando) {
    return (
      <li key={item.data} className="aguardando-item">
        <p>
          <strong>{formatarData(item.data)}:</strong> falta informar o saldo de{' '}
          {item.faltam.map((c) => c.nome).join(' e ')}.
          {item.informadas.length > 0 && (
            <span className="aguardando-ja">
              {' '}
              Já informado:{' '}
              {item.informadas.map((s) => `${s.conta} ${formatarMoeda(s.valor)}`).join(' · ')}.
            </span>
          )}
        </p>
        {podeEditar && (
          <span className="aguardando-acoes">
            {item.faltam.map((c) => (
              <button
                key={c.id}
                type="button"
                className="botao botao-secundario"
                onClick={() => setFormulario({ aberto: true, inicial: { data: item.data, contaId: c.id } })}
              >
                Informar {c.nome}
              </button>
            ))}
          </span>
        )}
      </li>
    )
  }

  const [ultimo, ...anteriores] = conferencia?.fechamentos ?? []

  return (
    <section className="pagina">
      <header className="pagina-cabecalho">
        <h1>Fechamento de contas</h1>
        <p>
          Confira se o saldo do banco bate com as entradas e saídas do sistema. Cada pessoa informa
          o saldo da conta que acompanha, e o sistema soma as contas e compara com o que foi
          lançado.
        </p>
      </header>

      <div className="barra">
        {ehAdmin && (
          <button
            type="button"
            className="botao botao-secundario botao-com-icone"
            onClick={() => setGerenciando(true)}
          >
            <Landmark size={18} aria-hidden="true" />
            Contas
          </button>
        )}
        {botaoInformar}
      </div>

      {falhou ? (
        <FalhaAoCarregar oQue="o fechamento de contas" aoTentar={recarregar} />
      ) : conferencia === null || saldos === null ? (
        <Carregando />
      ) : (
        <>
          {conferencia.aguardando.length > 0 && (
            <section className="aguardando" aria-labelledby="aguardando-titulo">
              <h2 id="aguardando-titulo">Saldos que ainda faltam</h2>
              <ul>{conferencia.aguardando.map(aguardando)}</ul>
            </section>
          )}

          {ultimo === undefined ? (
            <Vazio
              titulo="Nenhum fechamento ainda"
              texto={
                ativas.length === 0
                  ? 'Não há conta ativa. O administrador precisa cadastrar as contas bancárias.'
                  : `Informe o saldo de ${plural(ativas.length, 'conta', 'contas')} numa mesma data. Quando todas tiverem saldo, o sistema mostra o fechamento.`
              }
            >
              {botaoInformar}
            </Vazio>
          ) : (
            <>
              <section className="fechamento" aria-labelledby="fechamento-titulo">
                <header>
                  <h2 id="fechamento-titulo">Fechamento de {formatarData(ultimo.data)}</h2>
                  <Etiqueta fechamento={ultimo} />
                </header>
                <Livro fechamento={ultimo} />
              </section>

              {anteriores.length > 0 && (
                <section aria-labelledby="historico-titulo">
                  <h2 className="subtitulo-pagina" id="historico-titulo">
                    Fechamentos anteriores
                  </h2>
                  <ul className="lista historico">
                    {anteriores.map((f) => (
                      <li key={f.data}>
                        <details>
                          <summary>
                            <span className="historico-data">{formatarData(f.data)}</span>
                            <span className="historico-direita">
                              <span className="historico-valor">{formatarMoeda(f.saldo_total)}</span>
                              <Etiqueta fechamento={f} />
                            </span>
                          </summary>
                          <Livro fechamento={f} />
                        </details>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}

          <section aria-labelledby="informados-titulo">
            <h2 className="subtitulo-pagina" id="informados-titulo">
              Saldos informados
            </h2>
            {saldos.length === 0 ? (
              <p className="campo-dica">Nenhum saldo foi informado ainda.</p>
            ) : (
              <ul className="lista saldos-informados">
                {saldos.map((s) => (
                  <li key={s.id} className={s.cancelamento ? 'saldo-cancelado' : undefined}>
                    <span className="saldo-principal">
                      <strong>{s.conta.nome}</strong>
                      <span className="saldo-detalhe">
                        {formatarData(s.data_saldo)} · informado por {s.registrado_por} em{' '}
                        {formatarDataHora(s.registrado_em)}
                        {s.observacao && ` · ${s.observacao}`}
                      </span>
                      {s.cancelamento && (
                        <span className="saldo-detalhe">
                          Cancelado por {s.cancelamento.cancelado_por}: {s.cancelamento.motivo}
                        </span>
                      )}
                    </span>
                    <span className="saldo-valor">{formatarMoeda(s.valor)}</span>
                    {s.cancelamento ? (
                      <span className="etiqueta">Cancelado</span>
                    ) : (
                      ehAdmin && (
                        <button
                          type="button"
                          className="botao botao-texto"
                          aria-label={`Cancelar o saldo de ${s.conta.nome} em ${formatarData(s.data_saldo)}`}
                          onClick={() => setCancelando(s)}
                        >
                          Cancelar
                        </button>
                      )
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      <Gaveta
        aberta={formulario.aberto}
        titulo="Informar saldo"
        descricao="O saldo que o banco mostra numa conta, no fim de um dia."
        aoFechar={() => setFormulario({ aberto: false })}
      >
        {formulario.aberto && (
          <FormSaldo
            contas={ativas}
            inicial={formulario.inicial}
            aoSalvar={aoInformar}
            aoCancelar={() => setFormulario({ aberto: false })}
          />
        )}
      </Gaveta>

      <Gaveta
        aberta={cancelando !== null}
        titulo="Cancelar saldo informado"
        descricao="O saldo cancelado não é apagado: continua na lista, com o motivo."
        aoFechar={() => setCancelando(null)}
      >
        {cancelando && (
          <FormMotivo
            id="cancelar-saldo"
            resumo={
              <dl className="dados">
                <dt>Conta</dt>
                <dd>{cancelando.conta.nome}</dd>
                <dt>Data</dt>
                <dd>{formatarData(cancelando.data_saldo)}</dd>
                <dt>Saldo</dt>
                <dd>{formatarMoeda(cancelando.valor)}</dd>
              </dl>
            }
            legenda="Cancelar este saldo"
            explicacao="Use quando o saldo foi digitado errado. Depois de cancelar, a conta volta a ficar sem saldo nesta data e a pessoa pode informar o certo."
            botao="Cancelar saldo"
            fazendo="Cancelando…"
            enviar={(motivo) => cancelar(cancelando, motivo)}
            aoDesatualizar={recarregar}
            aoVoltar={() => setCancelando(null)}
          />
        )}
      </Gaveta>

      <Gaveta
        aberta={gerenciando}
        titulo="Contas bancárias"
        descricao="As contas da associação no banco. Só o administrador cadastra, renomeia ou desativa."
        aoFechar={() => setGerenciando(false)}
      >
        {gerenciando && (
          <ContasBancarias
            contas={todasContas ?? []}
            aoMudar={aoMudarContas}
            aoFechar={() => setGerenciando(false)}
          />
        )}
      </Gaveta>

      <Aviso mensagem={aviso} aoSumir={fecharAviso} />
    </section>
  )
}
