import {
  Building2,
  CalendarRange,
  ChartNoAxesColumn,
  HandCoins,
  House,
  KeyRound,
  Landmark,
  LogOut,
  Menu,
  ReceiptText,
  ShieldCheck,
  TrendingDown,
  TriangleAlert,
  Users,
  X,
} from 'lucide-react'
import { useCallback, useState } from 'react'
import { NavLink, Outlet } from 'react-router'

import { NOME_DO_PERFIL } from '../api/auth'
import logo from '../assets/logo-na-mochila.webp'
import FormMinhaSenha from '../pages/usuarios/FormMinhaSenha'
import { useSessao } from '../sessao/contexto'
import Aviso from './Aviso'
import Gaveta from './Gaveta'
import Monograma from './Monograma'

// `financeiro`: a tela mexe com dinheiro, e a secretaria não a vê no menu
const menu = [
  { to: '/', rotulo: 'Início', Icone: House, financeiro: false },
  { to: '/alunos', rotulo: 'Alunos', Icone: Users, financeiro: false },
  { to: '/mensalidades', rotulo: 'Mensalidades', Icone: ReceiptText, financeiro: true },
  { to: '/pendencias', rotulo: 'Pendências', Icone: TriangleAlert, financeiro: true },
  { to: '/cobrancas', rotulo: 'Cobrança de padrinhos', Icone: Building2, financeiro: true },
  { to: '/despesas', rotulo: 'Despesas', Icone: TrendingDown, financeiro: true },
  { to: '/receitas', rotulo: 'Receitas', Icone: HandCoins, financeiro: true },
  { to: '/caixa', rotulo: 'Caixa', Icone: ChartNoAxesColumn, financeiro: true },
  { to: '/fechamento', rotulo: 'Fechamento de contas', Icone: Landmark, financeiro: true },
  { to: '/previsao', rotulo: 'Previsão', Icone: CalendarRange, financeiro: true },
]

export default function Layout() {
  const [menuAberto, setMenuAberto] = useState(false)
  const [trocandoSenha, setTrocandoSenha] = useState(false)
  const [aviso, setAviso] = useState<string | null>(null)
  const { usuario, ehAdmin, veFinanceiro, sair } = useSessao()
  const fecharAviso = useCallback(() => setAviso(null), [])

  return (
    <div className="app">
      <aside className={`lateral${menuAberto ? ' aberta' : ''}`}>
        <div className="lateral-topo">
          <NavLink to="/" className="marca" onClick={() => setMenuAberto(false)}>
            <img className="marca-selo" src={logo} alt="" width={48} height={48} />
            <span className="marca-texto">
              <strong>Na Mochila</strong>
              <span>{veFinanceiro ? 'Gestão financeira' : 'Cadastros'}</span>
            </span>
          </NavLink>
          <button
            type="button"
            className="botao-menu"
            aria-label={menuAberto ? 'Fechar menu' : 'Abrir menu'}
            aria-expanded={menuAberto}
            aria-controls="menu-principal"
            onClick={() => setMenuAberto((aberto) => !aberto)}
          >
            {menuAberto ? <X size={22} /> : <Menu size={22} />}
          </button>
        </div>

        <nav id="menu-principal" className="menu" aria-label="Menu principal">
          {menu
            .filter((item) => veFinanceiro || !item.financeiro)
            .map(({ to, rotulo, Icone }) => (
              <NavLink key={to} to={to} end={to === '/'} onClick={() => setMenuAberto(false)}>
                <Icone size={19} strokeWidth={1.8} aria-hidden="true" />
                {rotulo}
              </NavLink>
            ))}
          {ehAdmin && (
            <>
              <p className="menu-secao">Administração</p>
              <NavLink to="/usuarios" onClick={() => setMenuAberto(false)}>
                <ShieldCheck size={19} strokeWidth={1.8} aria-hidden="true" />
                Usuários
              </NavLink>
            </>
          )}
        </nav>

        {usuario && (
          <div className="lateral-usuario">
            <div className="lateral-pessoa">
              <Monograma nome={usuario.nome} tamanho="p" />
              <span className="pessoa-texto">
                <strong>{usuario.nome}</strong>
                <span>{NOME_DO_PERFIL[usuario.perfil]}</span>
              </span>
            </div>
            <div className="lateral-acoes">
              <button
                type="button"
                className="lateral-acao"
                onClick={() => {
                  setMenuAberto(false)
                  setTrocandoSenha(true)
                }}
              >
                <KeyRound size={16} aria-hidden="true" />
                Trocar senha
              </button>
              <button type="button" className="lateral-acao" onClick={sair}>
                <LogOut size={16} aria-hidden="true" />
                Sair
              </button>
            </div>
          </div>
        )}
      </aside>

      <main className="conteudo">
        <Outlet />
      </main>

      <Gaveta
        aberta={trocandoSenha}
        titulo="Trocar minha senha"
        descricao="Depois de trocar, use a nova senha no próximo acesso."
        aoFechar={() => setTrocandoSenha(false)}
      >
        <FormMinhaSenha
          aoCancelar={() => setTrocandoSenha(false)}
          aoSalvar={() => {
            setTrocandoSenha(false)
            setAviso('Senha trocada')
          }}
        />
      </Gaveta>
      <Aviso mensagem={aviso} aoSumir={fecharAviso} />
    </div>
  )
}
