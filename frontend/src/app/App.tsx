import { BrowserRouter } from 'react-router-dom'
import { getBasename } from '../lib/config'
import { AppRouter } from './router'

export function App() {
  const basename = getBasename()
  return (
    <BrowserRouter basename={basename || undefined}>
      <AppRouter />
    </BrowserRouter>
  )
}
