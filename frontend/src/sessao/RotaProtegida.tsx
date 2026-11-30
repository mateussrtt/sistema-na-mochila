import { Navigate, Outlet, useLocation } from 'react-router'

import logo from '../assets/logo-na-mochila.webp'
import { useSessao } from './contexto'

/** Só mostra as telas para quem entrou. Quem não entrou vai para a tela de login. */
export default function RotaProtegida() {
  const { usuario, conferindo } = useSessao()
  const local = useLocation()

  if (conferindo) {
    return (
      <div className="abertura" role="status">
        <img className="marca-selo" src={logo} alt="" width={48} height={48} />
        <span>Abrindo o sistema…</span>
      </div>
    )
  }
  if (!usuario) {
    return <Navigate to="/entrar" replace state={{ voltarPara: local.pathname }} />
  }
  return <Outlet />
}
