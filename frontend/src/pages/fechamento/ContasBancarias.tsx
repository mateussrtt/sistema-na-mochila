import { Archive, ArchiveRestore, Check, Pencil } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { ApiError } from '../../api/client'
import { salvarConta, type ContaBancaria } from '../../api/fechamento'
import Campo from '../../components/Campo'
import { useSessao } from '../../sessao/contexto'
import { ligacaoDoCampo } from '../../utils/campo'
import { formatarData } from '../../utils/formato'

/** As contas que já existiam valem desde sempre; só as cadastradas depois mostram a data */
const VIGENTE_DESDE_SEMPRE = '2000-01-01'

type Props = {
  /** Todas as contas, ativas e inativas */
  contas: ContaBancaria[]
  /** Chamado depois de qualquer mudança, para a tela recarregar as contas */
  aoMudar: (mensagem: string) => void
  aoFechar: () => void
}

const NOME_MINIMO = 2
const NOME_MAXIMO = 60

function limpo(texto: string): string {
  return texto.trim().replace(/\s+/g, ' ')
}

function erroDoNome(texto: string): string | undefined {
  const nome = limpo(texto)
  if (!nome) return 'Informe o nome da conta.'
  if (nome.length < NOME_MINIMO) return `O nome deve ter pelo menos ${NOME_MINIMO} letras.`
  if (nome.length > NOME_MAXIMO) return `Use no máximo ${NOME_MAXIMO} caracteres.`
}

/** Mensagem que o servidor mandou (nome repetido, por exemplo) ou uma genérica */
function mensagemDoErro(erro: unknown): string {
  if (erro instanceof ApiError) return erro.campos.nome ?? erro.message
  return 'Não foi possível salvar. Tente de novo.'
}

/** Cadastra, renomeia, desativa e reativa as contas bancárias. Nenhuma é apagada. */
export default function ContasBancarias({ contas, aoMudar, aoFechar }: Props) {
  const { ehAdmin } = useSessao()
  const [novoNome, setNovoNome] = useState('')
  const [erroNovo, setErroNovo] = useState<string>()
  const [editando, setEditando] = useState<number | null>(null)
  const [nomeEditado, setNomeEditado] = useState('')
  const [erroEdicao, setErroEdicao] = useState<string>()
  const [erroGeral, setErroGeral] = useState<string>()
  // A gaveta cobre o aviso da página: a confirmação também aparece aqui dentro
  const [confirmacao, setConfirmacao] = useState<string>()
  const [ocupado, setOcupado] = useState(false)

  // As ativas primeiro; dentro de cada grupo a ordem alfabética que a API já devolve
  const ordenadas = [...contas].sort((a, b) => Number(b.ativo) - Number(a.ativo))

  async function adicionar(evento: FormEvent) {
    evento.preventDefault()
    const erro = erroDoNome(novoNome)
    setErroNovo(erro)
    setConfirmacao(undefined)
    if (erro) return

    setOcupado(true)
    try {
      await salvarConta({ nome: limpo(novoNome), ativo: true })
      setNovoNome('')
      setConfirmacao(`Conta “${limpo(novoNome)}” cadastrada`)
      aoMudar('Conta cadastrada')
    } catch (falha) {
      setErroNovo(mensagemDoErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  function comecarEdicao(conta: ContaBancaria) {
    setEditando(conta.id)
    setNomeEditado(conta.nome)
    setErroEdicao(undefined)
    setErroGeral(undefined)
    setConfirmacao(undefined)
  }

  async function salvarEdicao(evento: FormEvent, conta: ContaBancaria) {
    evento.preventDefault()
    const erro = erroDoNome(nomeEditado)
    setErroEdicao(erro)
    setErroNovo(undefined)
    setConfirmacao(undefined)
    if (erro) return

    setOcupado(true)
    try {
      await salvarConta({ nome: limpo(nomeEditado), ativo: conta.ativo }, conta.id)
      setEditando(null)
      setConfirmacao(`Conta renomeada para “${limpo(nomeEditado)}”`)
      aoMudar('Conta atualizada')
    } catch (falha) {
      setErroEdicao(mensagemDoErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  async function alternar(conta: ContaBancaria) {
    setErroGeral(undefined)
    setErroNovo(undefined)
    setConfirmacao(undefined)
    setOcupado(true)
    try {
      await salvarConta({ nome: conta.nome, ativo: !conta.ativo }, conta.id)
      setConfirmacao(`Conta “${conta.nome}” ${conta.ativo ? 'desativada' : 'reativada'}`)
      aoMudar(conta.ativo ? 'Conta desativada' : 'Conta reativada')
    } catch (falha) {
      setErroGeral(mensagemDoErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return (
    <div className="gaveta-formulario">
      <div className="gaveta-conteudo">
        {confirmacao && (
          <p className="confirmacao" role="status">
            <Check size={16} aria-hidden="true" />
            {confirmacao}
          </p>
        )}

        {ehAdmin && (
          <form className="categoria-nova" noValidate onSubmit={(e) => void adicionar(e)}>
            <Campo id="categoria-nova" rotulo="Nova conta" erro={erroNovo}>
              <input
                {...ligacaoDoCampo('categoria-nova', erroNovo)}
                value={novoNome}
                maxLength={NOME_MAXIMO}
                placeholder="Ex.: Conta de eventos"
                autoComplete="off"
                onChange={(e) => setNovoNome(e.target.value)}
              />
            </Campo>
            <button type="submit" className="botao botao-principal" disabled={ocupado}>
              Adicionar
            </button>
          </form>
        )}

        {contas.length === 0 ? (
          <p className="campo-dica">Nenhuma conta cadastrada ainda.</p>
        ) : (
          <ul className="categorias">
            {ordenadas.map((conta) => (
              <li key={conta.id} className={conta.ativo ? 'categoria' : 'categoria inativa'}>
                {editando === conta.id ? (
                  <form
                    className="categoria-edicao"
                    noValidate
                    onSubmit={(e) => void salvarEdicao(e, conta)}
                  >
                    <Campo
                      id={`conta-${conta.id}`}
                      rotulo={`Novo nome de ${conta.nome}`}
                      erro={erroEdicao}
                    >
                      <input
                        {...ligacaoDoCampo(`conta-${conta.id}`, erroEdicao)}
                        value={nomeEditado}
                        maxLength={NOME_MAXIMO}
                        autoComplete="off"
                        onChange={(e) => setNomeEditado(e.target.value)}
                      />
                    </Campo>
                    <div className="categoria-acoes">
                      <button
                        type="button"
                        className="botao botao-texto"
                        onClick={() => setEditando(null)}
                      >
                        Cancelar
                      </button>
                      <button type="submit" className="botao botao-principal" disabled={ocupado}>
                        Salvar
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <span className="categoria-nome">
                      {conta.nome}
                      {!conta.ativo && <span className="etiqueta">Inativa</span>}
                      {conta.vigente_desde > VIGENTE_DESDE_SEMPRE && (
                        <small className="campo-dica">
                          Vale a partir de {formatarData(conta.vigente_desde)}
                        </small>
                      )}
                    </span>
                    {ehAdmin && (
                      <span className="categoria-acoes">
                        <button
                          type="button"
                          className="botao botao-texto botao-com-icone"
                          disabled={ocupado}
                          aria-label={`Renomear ${conta.nome}`}
                          onClick={() => comecarEdicao(conta)}
                        >
                          <Pencil size={16} aria-hidden="true" />
                          Renomear
                        </button>
                        <button
                          type="button"
                          className="botao botao-texto botao-com-icone"
                          disabled={ocupado}
                          aria-label={`${conta.ativo ? 'Desativar' : 'Reativar'} ${conta.nome}`}
                          onClick={() => void alternar(conta)}
                        >
                          {conta.ativo ? (
                            <Archive size={16} aria-hidden="true" />
                          ) : (
                            <ArchiveRestore size={16} aria-hidden="true" />
                          )}
                          {conta.ativo ? 'Desativar' : 'Reativar'}
                        </button>
                      </span>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
        )}

        <p className="nota">
          Uma conta desativada não recebe saldos novos, mas os que já foram informados nela continuam
          no histórico. Contas não são apagadas. Cada conta ativa precisa ter saldo informado na data
          para o fechamento existir. Uma conta nova só é exigida a partir do dia em que foi
          cadastrada; nos dias anteriores ela vale zero, e os fechamentos antigos continuam valendo.
        </p>

        {erroGeral && (
          <p className="erro-geral" role="alert">
            {erroGeral}
          </p>
        )}
      </div>

      <footer className="gaveta-rodape">
        <span />
        <div className="gaveta-rodape-acoes">
          <button type="button" className="botao botao-principal" onClick={aoFechar}>
            Pronto
          </button>
        </div>
      </footer>
    </div>
  )
}
