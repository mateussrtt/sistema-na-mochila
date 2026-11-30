import { useState, type FormEvent } from 'react'

import { ApiError } from '../../api/client'
import { informarSaldo, type ContaBancaria } from '../../api/fechamento'
import Campo from '../../components/Campo'
import { ligacaoDoCampo } from '../../utils/campo'
import { formatarMoeda, hojeIso, lerSaldo } from '../../utils/formato'

type Props = {
  /** Só as contas ativas: uma inativa não recebe saldos novos */
  contas: ContaBancaria[]
  /** Data e conta já escolhidas, quando a pessoa veio de "falta informar" */
  inicial?: { data: string; contaId: number }
  /** Chamado depois de informar, com a mensagem de confirmação */
  aoSalvar: (mensagem: string) => void
  aoCancelar: () => void
}

type Erros = Partial<Record<'conta' | 'data' | 'valor' | 'observacao' | 'geral', string>>

const PRIMEIRA_DATA = '2000-01-01'
const OBSERVACAO_MAXIMA = 255

function erroDoSaldo(texto: string): string | undefined {
  const limpo = texto.trim()
  if (!limpo) return 'Informe o saldo da conta.'
  const valor = lerSaldo(limpo)
  if (valor === null) return 'Use só números, com até 2 casas decimais. Ex.: 1250,40 ou -320,50'
  if (Math.abs(valor) >= 100_000_000) return 'O saldo é alto demais.'
}

/** Espaços repetidos contam como um só, como no servidor */
function limpo(texto: string): string {
  return texto.trim().replace(/\s+/g, ' ')
}

/** Informa o saldo que o banco mostra numa conta, no fim de um dia (RF33). */
export default function FormSaldo({ contas, inicial, aoSalvar, aoCancelar }: Props) {
  const [conta, setConta] = useState(inicial ? String(inicial.contaId) : '')
  const [data, setData] = useState(inicial?.data ?? hojeIso())
  const [valor, setValor] = useState('')
  const [observacao, setObservacao] = useState('')
  const [tentou, setTentou] = useState(false)
  const [salvando, setSalvando] = useState(false)
  const [erroApi, setErroApi] = useState<Erros>({})

  function validar(): Erros {
    const erros: Erros = {}
    // Nenhuma conta vem escolhida: cada pessoa informa o saldo da conta que acompanha
    if (!conta) erros.conta = 'Escolha a conta.'
    if (!data) erros.data = 'Informe a data do saldo.'
    else if (data > hojeIso()) erros.data = 'A data do saldo não pode ser no futuro.'
    else if (data < PRIMEIRA_DATA) erros.data = 'Essa data é antiga demais.'
    const erroValor = erroDoSaldo(valor)
    if (erroValor) erros.valor = erroValor
    if (limpo(observacao).length > OBSERVACAO_MAXIMA) {
      erros.observacao = `Use no máximo ${OBSERVACAO_MAXIMA} caracteres.`
    }
    return erros
  }

  const erros: Erros = tentou ? { ...validar(), ...erroApi } : { ...erroApi }

  async function aoEnviar(evento: FormEvent) {
    evento.preventDefault()
    setTentou(true)
    setErroApi({})
    if (Object.keys(validar()).length > 0) return

    setSalvando(true)
    try {
      const criado = await informarSaldo({
        conta_id: Number(conta),
        data_saldo: data,
        valor: valor.trim().replace(',', '.'),
        observacao: limpo(observacao),
      })
      aoSalvar(`Saldo de ${criado.conta.nome} informado: ${formatarMoeda(criado.valor)}`)
    } catch (erro) {
      const api = erro instanceof ApiError ? erro : null
      const campos = api?.campos ?? {}
      const doServidor: Erros = {}
      if (campos.conta_id) doServidor.conta = campos.conta_id
      if (campos.data_saldo) doServidor.data = campos.data_saldo
      if (campos.valor) doServidor.valor = campos.valor
      if (campos.observacao) doServidor.observacao = campos.observacao
      if (Object.keys(doServidor).length === 0) {
        // 409: a conta já tem saldo nesta data. 422 sem campo: conta desativada enquanto abria
        if (api?.status === 409) doServidor.data = api.message
        else if (api?.status === 422) doServidor.conta = api.message
        else doServidor.geral = api?.message ?? 'Não foi possível salvar. Tente de novo.'
      }
      setErroApi(doServidor)
    } finally {
      setSalvando(false)
    }
  }

  return (
    <form className="gaveta-formulario" noValidate onSubmit={(e) => void aoEnviar(e)}>
      <div className="gaveta-conteudo">
        {contas.length === 0 && (
          <p className="aviso-valor" role="status">
            Não há conta ativa. Peça ao administrador para cadastrar uma conta.
          </p>
        )}

        <Campo id="saldo-conta" rotulo="Conta" erro={erros.conta}>
          <select
            {...ligacaoDoCampo('saldo-conta', erros.conta)}
            value={conta}
            onChange={(e) => setConta(e.target.value)}
          >
            <option value="">Escolha a conta…</option>
            {contas.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nome}
              </option>
            ))}
          </select>
        </Campo>

        <div className="campos-lado-a-lado">
          <Campo id="saldo-data" rotulo="Saldo do dia" erro={erros.data}>
            <input
              {...ligacaoDoCampo('saldo-data', erros.data)}
              type="date"
              min={PRIMEIRA_DATA}
              max={hojeIso()}
              value={data}
              onChange={(e) => setData(e.target.value)}
            />
          </Campo>
          <Campo id="saldo-valor" rotulo="Saldo no banco (R$)" erro={erros.valor}>
            <input
              {...ligacaoDoCampo('saldo-valor', erros.valor)}
              inputMode="decimal"
              placeholder="0,00"
              autoComplete="off"
              value={valor}
              onChange={(e) => setValor(e.target.value)}
            />
          </Campo>
        </div>

        <Campo
          id="saldo-observacao"
          rotulo="Observação"
          opcional
          erro={erros.observacao}
          dica="Por exemplo: de onde veio o saldo."
        >
          <input
            {...ligacaoDoCampo('saldo-observacao', erros.observacao, 'Por exemplo: de onde veio o saldo.')}
            maxLength={OBSERVACAO_MAXIMA}
            autoComplete="off"
            value={observacao}
            onChange={(e) => setObservacao(e.target.value)}
          />
        </Campo>

        <p className="nota">
          Informe o saldo que o extrato mostra no <strong>fim do dia</strong> escolhido. Se a conta
          está no vermelho, use o sinal de menos. Depois de informado, o saldo não pode ser
          apagado: só o administrador pode cancelá-lo, com o motivo.
        </p>

        {erros.geral && (
          <p className="erro-geral" role="alert">
            {erros.geral}
          </p>
        )}
      </div>

      <footer className="gaveta-rodape">
        <span />
        <div className="gaveta-rodape-acoes">
          <button type="button" className="botao botao-texto" onClick={aoCancelar}>
            Cancelar
          </button>
          <button
            type="submit"
            className="botao botao-principal"
            disabled={salvando || contas.length === 0}
          >
            {salvando ? 'Salvando…' : 'Informar saldo'}
          </button>
        </div>
      </footer>
    </form>
  )
}
