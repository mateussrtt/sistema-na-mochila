import { Navigate, Outlet } from 'react-router'

import { useSessao } from './contexto'

/**
 * Telas que mexem com dinheiro. A secretaria cuida só dos cadastros: se ela abrir um endereço
 * destas telas (por um link antigo, por exemplo), volta para o início. A API também recusa.
 */
export default function SoFinanceiro() {
  const { veFinanceiro } = useSessao()
  return veFinanceiro ? <Outlet /> : <Navigate to="/" replace />
}
