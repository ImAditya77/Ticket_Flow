import { useEffect, useState } from 'react'
import { ArrowRight, Eye, EyeOff, Ticket } from 'lucide-react'
import Staff from './Staff'
import Bookings from './Bookings'

async function request(path, body, token, method) {
  const response = await fetch('/api/' + path, {
    method: method || (path === 'users/me' ? 'PUT' : 'POST'),
    headers: {
      'Content-Type': 'application/json',
      ...(token && { Authorization: 'Bearer ' + token }),
    },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(10000),
  })
  if (response.status === 204) return
  if (response.ok && response.headers.get('Content-Type')?.includes('application/pdf')) return response.blob()
  const data = await response.json()
  if (!response.ok) {
    const message = Array.isArray(data.detail)
      ? data.detail.map(e => e.loc.at(-1) + ' — ' + e.msg).join('. ')
      : data.detail
    throw Object.assign(new Error(message), { status: response.status })
  }
  return data
}

function Poster() {
  return (
    <aside className="relative hidden overflow-hidden rounded-3xl bg-[#282061] p-10 text-white md:flex md:flex-col md:justify-between">
      <div className="text-xs font-semibold tracking-[.24em] text-violet-200">TICKETFLOW / LIVE</div>
      <h2 className="mt-12 text-5xl leading-[1.05] font-bold tracking-tight lg:text-6xl">Find your<br />front row<span className="text-[#caff75]">.</span></h2>
      <svg className="-mx-10 my-8" viewBox="0 0 480 245" aria-hidden="true">
        {Array.from({length: 60}, (_, i) => {
          const h = 18 + 91 * Math.abs(Math.sin(i * .125) * Math.cos(i * .065 + 1))
          return <line key={i} x1={i * 8 + 4} x2={i * 8 + 4} y1={123 - h} y2={123 + h}
            stroke={i > 28 && i < 44 ? '#caff75' : '#ab99ff'} strokeWidth="5" strokeLinecap="round" />
        })}
      </svg>
      <div className="flex justify-between border-t border-dashed border-white/40 pt-6 font-mono text-sm">
        <span>SECTION A</span><span>ROW 01</span><span>SEAT 10</span>
      </div>
    </aside>
  )
}

export default function Account() {
  const [session, setSession] = useState(null)
  const [register, setRegister] = useState(false)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [visible, setVisible] = useState(false)
  const user = session?.user
  const staff = ['ADMIN', 'ORGANISER'].includes(user?.role)

  useEffect(() => {
    request('auth/refresh').then(setSession).catch(e => {
      if (e.status !== 401) setError(e.status ? e.message : 'Could not reach TicketFlow.')
    }).finally(() => setBusy(false))
  }, [])

  async function run(action) {
    setBusy(true)
    setError('')
    setNote('')
    try {
      await action()
    } catch (e) {
      setError(e.status ? e.message : 'Could not reach TicketFlow. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    if (!data.mobile) data.mobile = null
    run(async () => {
      if (!session) {
        const { email, password } = data
        if (register) {
          await request('auth/register', data)
          setRegister(false)
          setVisible(false)
          setNote('Account created. Sign in to continue.')
          return
        }
        setSession(await request('auth/login', { email, password }))
        const eventId = new URLSearchParams(location.search).get('event')
        if (/^[a-f0-9]{32}$/.test(eventId)) location.assign('/events/' + eventId)
        setVisible(false)
        return
      }
      let current = session
      let updated
      try {
        updated = await request('users/me', data, current.access_token)
      } catch (e) {
        if (e.status !== 401) throw e
        try {
          current = await request('auth/refresh')
        } catch (refreshError) {
          if ([401, 403].includes(refreshError.status)) setSession(null)
          throw refreshError
        }
        updated = await request('users/me', data, current.access_token)
      }
      setSession({ ...current, user: updated })
      setNote('Profile saved.')
    })
  }

  const bookings = user?.role === 'CUSTOMER' && location.pathname === '/bookings'
  if (bookings || (staff && location.pathname === '/manage')) {
    async function api(path, method = 'GET', body) {
      try {
        return await request(path, body, session.access_token, method)
      } catch (e) {
        if (e.status !== 401) throw e
        const renewed = await request('auth/refresh').catch(error => {
          setSession(null)
          throw error
        })
        setSession(renewed)
        return request(path, body, renewed.access_token, method)
      }
    }
    return bookings ? <Bookings api={api}/> : <Staff api={api} admin={user.role === 'ADMIN'} />
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-8 sm:py-12">
      <header className="mb-10 flex items-center justify-between">
        <a href="/" className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <Ticket className="-rotate-12 text-indigo-600" size={34} />TicketFlow
        </a>
        <a href="/status" className="text-sm text-slate-600 hover:underline">System status</a>
      </header>
      <div className="grid gap-12 md:grid-cols-2 lg:gap-20">
        <Poster />
        <section className="my-auto w-full max-w-md justify-self-center py-6">
          <h1 className="text-3xl font-bold tracking-tight">{user ? 'Your profile' : register ? 'Create an account' : 'Welcome back'}</h1>
          <div className="mt-3 flex gap-5 text-sm font-semibold text-indigo-700">
            <a href="/">Browse events</a>
            {user?.role === 'CUSTOMER' && <a href="/bookings">My bookings</a>}
            {staff && <a href="/manage">Manage events</a>}
          </div>
          <p className="mt-2 mb-7 break-words text-slate-600">{user ? user.email + ' · ' + user.role : register ? 'Set up your TicketFlow customer profile.' : 'Sign in to your TicketFlow account.'}</p>
          <form key={user ? 'profile' : String(register)} onSubmit={submit} className="account grid gap-5">
            {(register || user) && <>
              <label>Full name<input name="name" autoComplete="name" required maxLength={120} defaultValue={user?.name} /></label>
              <label>Mobile number (optional)<input name="mobile" type="tel" autoComplete="tel" pattern="[+]?[0-9]{7,15}" title="7 to 15 digits with an optional leading +" defaultValue={user?.mobile || ''} /></label>
            </>}
            {!user && <>
              <label>Email address<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>
              <div className="relative">
                <label>Password<input className="pr-12" name="password" type={visible ? 'text' : 'password'} autoComplete={register ? 'new-password' : 'current-password'} required minLength={8} maxLength={128} placeholder={register ? 'At least 8 characters' : ''} /></label>
                <button type="button" className="absolute right-4 bottom-3.5 text-slate-500" aria-label={visible ? 'Hide password' : 'Show password'} onClick={() => setVisible(!visible)}>
                  {visible ? <EyeOff size={19} /> : <Eye size={19} />}
                </button>
              </div>
            </>}
            {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
            {note && <p role="status" className="text-sm text-emerald-700">{note}</p>}
            <button disabled={busy} className="flex items-center justify-center gap-3 rounded-xl bg-indigo-600 p-3.5 font-semibold text-white hover:bg-indigo-700 disabled:opacity-60">
              {busy ? 'Please wait…' : user ? 'Save changes' : register ? 'Create account' : 'Sign in'} <ArrowRight size={18} />
            </button>
          </form>
          <div className="mt-6 text-center text-sm text-slate-600">
            {!user && (register ? 'Already registered? ' : 'New to TicketFlow? ')}
            <button disabled={busy} className="font-semibold text-indigo-700 hover:underline" onClick={() => {
              if (user) return run(async () => {
                await request('auth/logout')
                setSession(null)
              })
              setRegister(!register)
              setVisible(false)
              setNote('')
              setError('')
            }}>{user ? 'Sign out' : register ? 'Sign in' : 'Create account'}</button>
          </div>
        </section>
      </div>
    </main>
  )
}
