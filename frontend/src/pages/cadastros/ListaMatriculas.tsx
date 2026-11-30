import { Building2, CalendarDays, ChevronRight, GraduationCap, Plus } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import {
  listarMatriculas,
  NOME_DA_BOLSA,
  type Matricula,
  type SituacaoMatricula,
} from '../../api/cadastros'
import { listarPadrinhos, type Padrinho } from '../../api/padrinhos'
import Aviso from '../../components/Aviso'
import Busca from '../../components/Busca'
import { Carregando, FalhaAoCarregar, Vazio } from '../../components/EstadoLista'
import Gaveta from '../../components/Gaveta'
import Monograma from '../../components/Monograma'
import { useAtraso } from '../../hooks/useAtraso'
import { useSessao } from '../../sessao/contexto'
import { formatarData, formatarMoeda, plural } from '../../utils/formato'
import DetalheMatricula from './DetalheMatricula'
import FormMatricula from './FormMatricula'

const SITUACOES: { valor: SituacaoMatricula; rotulo: string }[] = [
  { valor: 'ativas', rotulo: 'Ativas' },
  { valor: 'encerradas', rotulo: 'Encerradas' },
  { valor: 'todas', rotulo: 'Todas' },
]

type Gaveta = { modo: 'nova' } | { modo: 'detalhe'; matricula: Matricula } | null

function resumo(
  total: number,
  situacao: SituacaoMatricula,
  busca: string,
  soBolsistas: boolean,
  empresa: string | undefined,
): string {
  const matriculas = plural(total, 'matrícula', 'matrículas')
  const sufixo = total === 1 ? '' : 's'
  const filtro = { ativas: ` ativa${sufixo}`, encerradas: ` encerrada${sufixo}`, todas: '' }[
    situacao
  ]
  const bolsistas = soBolsistas ? ' com bolsa' : ''
  const deEmpresa = empresa ? ` apadrinhada${total === 1 ? '' : 's'} por ${empresa}` : ''
  const texto = `${matriculas}${filtro}${bolsistas}${deEmpresa}`
  return busca ? `${texto} para “${busca}”` : texto
}

export default function ListaMatriculas() {
  const [busca, setBusca] = useState('')
  const [situacao, setSituacao] = useState<SituacaoMatricula>('ativas')
  const [soBolsistas, setSoBolsistas] = useState(false)
  const [padrinhoId, setPadrinhoId] = useState<number | null>(null)
  const [padrinhos, setPadrinhos] = useState<Padrinho[]>([])
  const [matriculas, setMatriculas] = useState<Matricula[] | null>(null)
  const [falhou, setFalhou] = useState(false)
  const [versao, setVersao] = useState(0)
  const [gaveta, setGaveta] = useState<Gaveta>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const buscaAtrasada = useAtraso(busca.trim())
  const { podeCadastrar } = useSessao()

  // As empresas (ativas e inativas) para o filtro. Sem elas, o filtro simplesmente não aparece
  useEffect(() => {
    const controle = new AbortController()
    listarPadrinhos('', 'todos', controle.signal)
      .then(setPadrinhos)
      .catch(() => undefined)
    return () => controle.abort()
  }, [versao])

  useEffect(() => {
    const controle = new AbortController()
    listarMatriculas(buscaAtrasada, situacao, soBolsistas, controle.signal, padrinhoId)
      .then((lista) => {
        setMatriculas(lista)
        setFalhou(false)
      })
      .catch(() => {
        if (!controle.signal.aborted) setFalhou(true)
      })
    return () => controle.abort()
  }, [buscaAtrasada, situacao, soBolsistas, padrinhoId, versao])

  function recarregar() {
    setFalhou(false)
    setVersao((v) => v + 1)
  }
  const fecharAviso = useCallback(() => setAviso(null), [])

  function aoSalvar(mensagem: string) {
    setGaveta(null)
    setAviso(mensagem)
    recarregar()
  }

  return (
    <>
      <div className="barra">
        <Busca
          id="busca-matriculas"
          rotulo="Buscar matrículas"
          valor={busca}
          aoMudar={setBusca}
          placeholder="Buscar aluno ou empresa"
        />
        <div className="segmentos" role="group" aria-label="Situação">
          {SITUACOES.map((s) => (
            <button
              key={s.valor}
              type="button"
              aria-pressed={situacao === s.valor}
              onClick={() => setSituacao(s.valor)}
            >
              {s.rotulo}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="filtro-chip"
          aria-pressed={soBolsistas}
          onClick={() => setSoBolsistas((v) => !v)}
        >
          <GraduationCap size={16} aria-hidden="true" />
          Só bolsistas
        </button>
        {padrinhos.length > 0 && (
          <select
            className="filtro-select"
            aria-label="Empresa padrinha"
            value={padrinhoId ?? ''}
            onChange={(e) => setPadrinhoId(e.target.value ? Number(e.target.value) : null)}
          >
            <option value="">Todas as empresas</option>
            {padrinhos.map((p) => (
              <option key={p.id} value={p.id}>
                {p.nome}
                {!p.ativo && ' (inativa)'}
              </option>
            ))}
          </select>
        )}
        {podeCadastrar && (
          <button
            type="button"
            className="botao botao-principal botao-com-icone"
            onClick={() => setGaveta({ modo: 'nova' })}
          >
            <Plus size={18} aria-hidden="true" />
            Nova matrícula
          </button>
        )}
      </div>

      {falhou ? (
        <FalhaAoCarregar oQue="as matrículas" aoTentar={recarregar} />
      ) : matriculas === null ? (
        <Carregando />
      ) : matriculas.length === 0 ? (
        padrinhoId && !buscaAtrasada ? (
          <Vazio
            titulo="Nenhuma matrícula apadrinhada por esta empresa"
            texto="Matricule um aluno escolhendo a bolsa apadrinhada e esta empresa."
          />
        ) : soBolsistas && !buscaAtrasada ? (
          <Vazio
            titulo="Nenhum bolsista nesta lista"
            texto="Matrículas com bolsa parcial ou integral aparecem aqui."
          />
        ) : buscaAtrasada ? (
          <Vazio
            titulo={`Nenhuma matrícula encontrada para “${buscaAtrasada}”`}
            texto="Confira a grafia do nome do aluno."
          />
        ) : situacao === 'encerradas' ? (
          <Vazio
            titulo="Nenhuma matrícula encerrada"
            texto="Matrículas encerradas aparecem aqui, com o histórico preservado."
          />
        ) : (
          <Vazio
            titulo="Nenhuma matrícula ainda"
            texto="Matricule um aluno e defina o valor da mensalidade para que ela passe a ser cobrada."
          >
            {podeCadastrar && (
              <button
                type="button"
                className="botao botao-principal botao-com-icone"
                onClick={() => setGaveta({ modo: 'nova' })}
              >
                <Plus size={18} aria-hidden="true" />
                Nova matrícula
              </button>
            )}
          </Vazio>
        )
      ) : (
        <>
          <p className="resumo">
            {resumo(
              matriculas.length,
              situacao,
              buscaAtrasada,
              soBolsistas,
              padrinhos.find((p) => p.id === padrinhoId)?.nome,
            )}
          </p>
          <ul className="lista">
            {matriculas.map((matricula) => {
              const encerrada = matricula.situacao === 'encerrada'
              const temBolsa = matricula.bolsa !== 'nenhuma'
              return (
                <li key={matricula.id}>
                  <button
                    type="button"
                    className="linha"
                    onClick={() => setGaveta({ modo: 'detalhe', matricula })}
                  >
                    <Monograma nome={matricula.aluno.nome} apagado={encerrada} />
                    <span className="linha-principal">
                      <span className="linha-titulo">
                        {matricula.aluno.nome}
                        {temBolsa && (
                          <span className="etiqueta etiqueta-bolsa">
                            {NOME_DA_BOLSA[matricula.bolsa]}
                          </span>
                        )}
                        {encerrada && <span className="etiqueta">Encerrada</span>}
                      </span>
                      <span className="linha-detalhes">
                        <span>
                          <CalendarDays size={14} aria-hidden="true" />
                          {encerrada && matricula.data_encerramento
                            ? `${formatarData(matricula.data_inicio)} a ${formatarData(matricula.data_encerramento)}`
                            : `Desde ${formatarData(matricula.data_inicio)}`}
                        </span>
                        {matricula.padrinho && (
                          <span>
                            <Building2 size={14} aria-hidden="true" />
                            Apadrinhado por {matricula.padrinho.nome}
                          </span>
                        )}
                      </span>
                    </span>
                    <span className="linha-lateral">
                      <span className="linha-rotulo">Mensalidade</span>
                      <span>
                        {matricula.bolsa === 'integral'
                          ? 'Não paga'
                          : formatarMoeda(matricula.valor_mensalidade)}
                      </span>
                    </span>
                    <ChevronRight size={18} className="linha-seta" aria-hidden="true" />
                  </button>
                </li>
              )
            })}
          </ul>
        </>
      )}

      <Gaveta
        aberta={gaveta !== null}
        titulo={gaveta?.modo === 'detalhe' ? gaveta.matricula.aluno.nome : 'Nova matrícula'}
        descricao={
          gaveta?.modo !== 'detalhe'
            ? 'Escolha o aluno e defina o valor da mensalidade.'
            : podeCadastrar
              ? 'Dados da matrícula e encerramento.'
              : 'Dados da matrícula. Seu perfil pode consultar, mas não alterar.'
        }
        aoFechar={() => setGaveta(null)}
      >
        {gaveta?.modo === 'detalhe' ? (
          <DetalheMatricula
            key={gaveta.matricula.id}
            matricula={gaveta.matricula}
            aoEncerrar={aoSalvar}
            aoFechar={() => setGaveta(null)}
          />
        ) : (
          <FormMatricula aoSalvar={aoSalvar} aoCancelar={() => setGaveta(null)} />
        )}
      </Gaveta>

      <Aviso mensagem={aviso} aoSumir={fecharAviso} />
    </>
  )
}
