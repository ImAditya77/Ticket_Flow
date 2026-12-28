import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Database, Monitor, RefreshCw, Server, Ticket } from 'lucide-react'
import './styles.css'
import Account from './Account'
import Catalog from './Catalog'
import { Viewer, refreshSession } from './session'

async function probe(path, expected) {
  try {
    const response = await fetch('/api/' + path, { signal: AbortSignal.timeout(5000) })
    return response.ok && (await response.json()).status === expected
  } catch {
    return false
  }
}

function App() {
  const [result, setResult] = useState(null)

  async function refresh() {
    setResult(null)
    const [api, database] = await Promise.all([probe('health', 'ok'), probe('ready', 'ready')])
    setResult({ api, database })
  }

  useEffect(() => { refresh() }, [])
  const services = [
    [Monitor, 'Frontend', 'React + Vite', 'Online'],
    [Server, 'API', 'FastAPI', !result ? 'Checking' : result.api ? 'Online' : 'Offline'],
    [Database, 'Database', 'MySQL', !result ? 'Checking' : result.database ? 'Online' : result.api ? 'Unavailable' : 'Unknown'],
  ]

  return (
    <main className="mx-auto max-w-2xl px-5 py-12 sm:py-24">
      <header className="flex items-center gap-2 text-2xl font-bold tracking-tight">
        <Ticket className="-rotate-12 text-indigo-600" size={34} />TicketFlow
      </header>
      <section className="mt-10 rounded-3xl border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center justify-between gap-2 p-6 sm:p-8">
          <div>
            <p className="text-xs font-bold tracking-widest text-indigo-600">DEVELOPMENT</p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">System status</h1>
          </div>
          <button onClick={refresh} disabled={!result} aria-label="Refresh status"
            className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 p-3 text-sm font-medium hover:bg-indigo-50">
            <RefreshCw size={16} className={!result ? 'animate-spin' : ''} />
            <span className="hidden sm:inline">Refresh</span>
          </button>
        </div>
        <ul aria-live="polite">
          {services.map(([Icon, name, stack, status]) => (
            <li key={name} className="flex items-center gap-4 border-t border-slate-100 px-6 py-5 sm:px-8">
              <Icon className="text-slate-500" />
              <div className="grow font-semibold">{name}<p className="text-sm font-normal text-slate-500">{stack}</p></div>
              <span className={'rounded-full px-3 py-1 text-xs font-semibold ' + (status === 'Online'
                ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800')}>{status}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}

const path = location.pathname
const account = ['/account', '/manage', '/bookings'].includes(path)
const code = path.match(/^\/events\/([a-z0-9]+)$/i)?.[1]
document.title = 'TicketFlow · ' + (path === '/bookings' ? 'My bookings' : path === '/status' ? 'System status' : account ? 'Account' : 'Discover events')
function Site() {
  const [session, setSession] = useState(undefined)
  const [offline, setOffline] = useState(false)
  async function restore() {
    setOffline(false)
    try { setSession(await refreshSession()) }
    catch (e) {
      if (e.status === 401) setSession(null)
      else setOffline(true)
    }
  }
  useEffect(() => {
    restore()
    const resume = event => { if (event.persisted) location.reload() }
    window.addEventListener('pageshow', resume)
    return () => window.removeEventListener('pageshow', resume)
  }, [])
  return <Viewer.Provider value={session}>
    {account && session === undefined
      ? <main className="p-12 text-center" role="status">{offline
        ? <>Could not load your account. <button className="link" onClick={restore}>Try again</button></>
        : 'Opening your account…'}</main>
      : account ? <Account session={session} setSession={setSession}/> : <Catalog code={code}/>}
  </Viewer.Provider>
}
createRoot(document.getElementById('root')).render(path === '/status' ? <App/> : <Site/>)
