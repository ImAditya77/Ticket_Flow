import { useState } from 'react'
import { ArrowRight, Check, Eye, EyeOff, LogOut, MapPin, Ticket, UserRound } from 'lucide-react'
import { Header } from './Catalog'
import { categories, initials, refreshSession, request } from './session'
import Staff from './Staff'
import Bookings from './Bookings'

const params = new URLSearchParams(location.search)
const eventId = params.get('event')
const returning = /^[a-f0-9]{32}$/.test(eventId)

function Password({confirm, signup}) {
  const [visible, show] = useState(false)
  const label = confirm ? 'Confirm password' : 'Password'
  return <label>{label}
    <span className="secret-field">
      <input aria-label={label} name={confirm ? 'confirmation' : 'password'} required minLength={8} maxLength={128}
        type={visible ? 'text' : 'password'} autoComplete={signup ? 'new-password' : 'current-password'}
        placeholder={confirm ? 'Re-enter your password' : signup ? 'At least 8 characters' : 'Enter your password'}/>
      <button type="button" aria-label={(visible ? 'Hide ' : 'Show ') + label.toLowerCase()}
        onClick={() => show(!visible)}>{visible ? <EyeOff size={18}/> : <Eye size={18}/>}</button>
    </span>
  </label>
}

function Profile({user, busy, logout, save, notice, clear}) {
  const [editing, edit] = useState(false)
  const [interests, choose] = useState(user.interests)
  const staff = user.role !== 'CUSTOMER'
  function cancel() {
    clear()
    choose(user.interests)
    edit(false)
  }
  function submit(e) {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    data.mobile = data.mobile.replace(/[ ()-]/g,'') || null
    save({...data, interests}, () => edit(false))
  }
  return <div className="profile-grid">
    <aside className="member-pass">
      <div className="pass-art"></div>
      <div className="pass-info">
        <strong className="avatar">{initials(user.name)}</strong>
        <h2>{user.name}</h2><p>{user.email}</p>
        {user.city && <p className="pass-city"><MapPin size={15}/>{user.city}</p>}
        <nav>
          <a href="/account" aria-current="page"><UserRound size={18}/>My profile</a>
          <a href={staff ? '/manage' : '/bookings'}><Ticket size={18}/>{staff ? 'Manage events' : 'My bookings'}</a>
          <button disabled={busy} onClick={logout}><LogOut size={18}/>Sign out</button>
        </nav>
      </div>
    </aside>
    <section className="member-sheet">
      <div className="member-title"><div><p className="eyebrow">My account</p>
        <h1>{editing ? 'Edit profile' : 'My profile'}</h1></div>
        {!editing && <button className="soft-btn" onClick={() => { clear(); edit(true) }}>Edit profile</button>}
      </div>
      {notice}
      {editing ? <form className="member-form" onSubmit={submit}>
        <fieldset disabled={busy}>
          <label>Full name<input name="name" autoComplete="name" defaultValue={user.name} required maxLength={120}/></label>
          <div className="field-pair">
            <label>Mobile number<input name="mobile" type="tel" autoComplete="tel" defaultValue={user.mobile || ''} placeholder="+91 98765 43210" maxLength={24}/></label>
            <label>Home city<input name="city" autoComplete="address-level2" defaultValue={user.city || ''} maxLength={80} placeholder="Your city"/></label>
          </div>
          <label>About me<textarea name="bio" defaultValue={user.bio || ''} rows={3} maxLength={240} placeholder="What makes a great night out for you?"/></label>
          <div><h3>Favourite events</h3><p className="hint">Get quick filters on your Explore page.</p>
            <div className="chips">{categories.map(c => {
              const active = interests.includes(c)
              return <button type="button" aria-pressed={active} key={c}
                onClick={() => choose(active ? interests.filter(i => i !== c) : [...interests,c])}>
                {active && <Check size={15}/>}{c}</button>
            })}</div>
          </div>
          <div className="member-actions"><button className="solid-btn">{busy ? 'Saving…' : 'Save changes'}</button>
            <button type="button" onClick={cancel}>Cancel</button></div>
        </fieldset>
      </form> : <>
        <dl className="profile-data">
          {[['Full name',user.name],['Email address',user.email],['Mobile number',user.mobile],['Home city',user.city],['About me',user.bio]].map(([key,value]) =>
            <div key={key}><dt>{key}</dt><dd>{value || <span>Not added</span>}</dd></div>)}
        </dl>
        <h3>Favourite events</h3>
        {user.interests.length ? <div className="chips">{user.interests.map(c =>
          <a key={c} href={'/?category=' + encodeURIComponent(c)}>{c}<ArrowRight size={14}/></a>)}</div>
          : <p className="hint">Edit your profile to add event categories for faster browsing.</p>}
      </>}
    </section>
  </div>
}

export default function Account({session, setSession}) {
  const [signup, setSignup] = useState(params.get('mode') === 'signup')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [email, setEmail] = useState('')
  const user = session?.user
  const bookings = location.pathname === '/bookings'
  const manage = location.pathname === '/manage'

  function mode(value) {
    setSignup(value)
    setError('')
    setNote('')
    const url = new URL(location.href)
    if (value) url.searchParams.set('mode','signup')
    else url.searchParams.delete('mode')
    history.replaceState(null,'',url)
  }
  async function run(action) {
    if (busy) return
    setBusy(true)
    setError('')
    setNote('')
    try { await action() }
    catch (e) {
      setError(e.status === 409 ? 'This email already has an account. Sign in with your password.'
        : e.status ? e.message : 'Could not reach TicketFlow. Check your connection and try again.')
    } finally { setBusy(false) }
  }
  async function api(path, method = 'GET', body) {
    try { return await request(path, body, session.access_token, method) }
    catch (e) {
      if (e.status !== 401) throw e
      const renewed = await refreshSession().catch(error => {
        if ([401,403].includes(error.status)) setSession(null)
        throw error
      })
      setSession(renewed)
      return request(path, body, renewed.access_token, method)
    }
  }
  function submit(e) {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    if (signup && !data.name.trim()) return setError('Enter your full name.')
    if (signup && data.password !== data.confirmation) return setError('Passwords do not match. Please try again.')
    delete data.confirmation
    run(async () => {
      const next = await request(signup ? 'auth/signup' : 'auth/login', data)
      setSession(next)
      if (returning) return location.replace('/events/' + eventId)
      if (signup) setNote('Your account is ready. You can now book events or personalise your profile.')
      history.replaceState(null,'',location.pathname)
    })
  }
  function save(data, done) {
    if (!data.name.trim()) return setError('Enter your full name.')
    if (data.mobile && !/^\+?\d{7,15}$/.test(data.mobile)) return setError('Enter a mobile number with 7 to 15 digits.')
    run(async () => {
      const updated = await api('users/me','PUT',data)
      setSession(current => ({...current, user:updated}))
      setNote('Profile saved.')
      done()
    })
  }
  function logout() {
    run(async () => {
      await request('auth/logout')
      location.replace('/account')
    })
  }
  if (user && bookings && user.role === 'CUSTOMER') return <Bookings api={api}/>
  if (user && manage && user.role !== 'CUSTOMER') return <Staff api={api} admin={user.role === 'ADMIN'}/>
  const notice = error ? <p className="notice bad" role="alert">{error}</p> :
    note ? <p className="notice" role="status">{note}</p> : null
  return <main className="catalog member">
    <Header auth/>
    {user ? <Profile user={user} save={save} clear={() => { setNote(''); setError('') }} busy={busy} logout={logout} notice={notice}/> :
      <div className="access">
        <aside className="showcase">
          <p className="kicker">TicketFlow Live</p>
          <div><h2>See you in<br/>the crowd<span>.</span></h2>
            <p>Pick your seats, keep your tickets and get ready for the show.</p></div>
        </aside>
        <section className="access-form">
          <div className="switcher">{[false,true].map(value =>
            <button key={String(value)} aria-pressed={signup === value} disabled={busy} onClick={() => mode(value)}>{value ? 'Sign up' : 'Sign in'}</button>)}</div>
          <h1>{signup ? 'Create your account' : 'Welcome back'}</h1>
          <p className="hint">{returning ? 'Continue to your event after signing in.' : bookings ? 'Sign in to view your tickets.' :
            manage ? 'Sign in with your staff account.' : signup ? 'Join TicketFlow to start booking events.' : 'Sign in to manage your tickets and profile.'}</p>
          <form key={String(signup)} className="member-form" onSubmit={submit}>
            <fieldset disabled={busy}>
              {signup && <label>Full name<input name="name" required autoComplete="name" maxLength={120} placeholder="Your full name"/></label>}
              <label>Email address<input name="email" type="email" autoComplete="username" required maxLength={254}
                placeholder="you@example.com" value={email} onChange={e => setEmail(e.target.value)}/></label>
              <Password signup={signup}/>
              {signup && <Password confirm signup/>}
              {notice}
              <button className="solid-btn">{busy ? 'Please wait…' : signup ? 'Create account' : 'Sign in'}<ArrowRight size={18}/></button>
            </fieldset>
          </form>
          <p className="access-foot">{signup ? 'Already have an account?' : 'New to TicketFlow?'} <button disabled={busy} onClick={() => mode(!signup)}>{signup ? 'Sign in' : 'Create account'}</button></p>
        </section>
      </div>}
  </main>
}
