import { useContext, useEffect, useState } from 'react'
import { useLiveSeats } from './useLiveSeats'
import { ArrowLeft, ArrowUpRight, CalendarDays, MapPin, Search, Ticket, X } from 'lucide-react'
import './catalog.css'
import { Viewer, initials } from './session'
import './member.css'
import { groupRows, subtotal, toggleSeat } from './seats'
import { useReservation } from './useReservation'

export const money = paise => (paise / 100).toLocaleString('en-IN', {style: 'currency', currency: 'INR', minimumFractionDigits: 0})
export const showtime = event => new Date(event.starts_at).toLocaleString('en-IN', {
  timeZone: event.timezone, weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})

export function Header({auth = false}) {
  const session = useContext(Viewer)
  const user = session?.user
  const customer = user?.role === 'CUSTOMER'
  const event = location.pathname.match(/^\/events\/([a-f0-9]{32})$/)?.[1]
  const query = event ? '?event=' + event : ''
  return <header className="topbar">
    <a href="/" className="brand"><Ticket size={30} strokeWidth={2.6}/>TicketFlow</a>
    <nav className="member-nav" aria-label="Main">
      <a href="/" className="explore-link">Explore events</a>
      {user ? <>
        <a href={customer ? '/bookings' : '/manage'}>{customer ? 'My bookings' : 'Manage events'}</a>
        <a href="/account" className="person" aria-label="My profile"><b>{initials(user.name)}</b>
          <span>{user.name.split(' ')[0]}</span></a>
      </> : auth ? <a href="/" className="mobile-explore">Explore events</a> : session === undefined
        ? <a href="/account">Account</a> : <>
          <a href={'/account' + query}>Sign in</a>
          <a className="join" href={'/account?mode=signup' + (event ? '&event=' + event : '')}>Sign up</a>
        </>}
    </nav>
  </header>
}

async function get(path) {
  const response = await fetch('/api/events' + path)
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check your filters and try again.')
  return data
}

function Artwork({ event, alt }) {
  if (event.banner_url) return <img src={event.banner_url} referrerPolicy="no-referrer" alt="" />
  const wave = alt ?? (parseInt(event.id[0], 16) % 2 === 0)
  return <svg viewBox="0 0 560 280" aria-hidden="true" preserveAspectRatio="xMidYMid slice">
    <rect width="560" height="280" fill={wave ? '#192743' : '#ff714f'}/>
    {wave ? <>
      {Array.from({length: 34}, (_, i) => <path key={i} stroke={i < 16 ? '#a69cff' : '#a6efcf'} fill="none"
        strokeWidth="2.8" d={`M-15 ${50+i*6} C112 ${-150+i*13} 104 ${330-i*3} 277 ${75+i*6} S467 ${40+i*4} 600 ${170+i*5}`}/>)}
      <circle cx="385" cy="122" r="57" fill="#ffd786"/>
    </> : <>
      <circle cx="155" cy="155" r="126" fill="#ffce74"/>
      <g transform="translate(347 147)">
        <circle r="175" fill="#20183f"/>
        {Array.from({length: 22}, (_, i) => <circle key={i} r={61+i*5} fill="none" stroke="#66578c" strokeWidth="1"/>)}
        <circle r="56" fill="#ff9878"/><circle r="12" fill="#20183f"/>
      </g>
      <path d="M117 30L130 110L209 123L130 136L117 216L104 136L25 123L104 110Z" fill="#fff7d8"/>
    </>}
  </svg>
}

function Hero() {
  return <section className="hero spotlight">
    <div><p className="kicker">TicketFlow Live</p>
      <h1>Find your<br/>front row<span>.</span></h1>
      <p>Discover live events and choose your seats.</p>
      <a href="#upcoming">Explore events <ArrowUpRight size={18}/></a>
    </div>
  </section>
}

function Explore() {
  const user = useContext(Viewer)?.user
  const params = new URLSearchParams(location.search)
  const [events, setEvents] = useState([])
  const [next, setNext] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  async function load(cursor) {
    setLoading(true)
    setError('')
    const query = new URLSearchParams()
    for (const key of ['q','city','date','category']) if (params.get(key)) query.set(key, params.get(key))
    if (params.get('budget')) query.set('max_price_paise', Math.round(Number(params.get('budget')) * 100))
    if (cursor) query.set('cursor', cursor)
    try {
      const data = await get('?' + query)
      setEvents(old => cursor ? [...old, ...data.items] : data.items)
      setNext(data.next_cursor)
    } catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])
  return <>
    <Hero />
    <form className="filters" action="/" method="get">
      <label><Search size={19}/><input aria-label="Search events" name="q" placeholder="Search events or venues" defaultValue={params.get('q') || ''}/></label>
      <label><MapPin size={18}/><input aria-label="City" name="city" placeholder="City" defaultValue={params.get('city') || ''}/></label>
      <label><input aria-label="Category" name="category" placeholder="Category" list="categories" defaultValue={params.get('category') || ''}/></label>
      <datalist id="categories">{['Music','Comedy','Sports','Theatre','Festival'].map(c => <option key={c}>{c}</option>)}</datalist>
      <label><input aria-label="Event date" type="date" name="date" defaultValue={params.get('date') || ''}/></label>
      <label><input aria-label="Maximum price in rupees" placeholder="Max ₹" name="budget" type="number" min="0" step="0.01" defaultValue={params.get('budget') || ''}/></label>
      <button className="primary">Search</button>
    </form>
    {user && (user.city || user.interests.length > 0) && <nav className="suggestions" aria-label="Your preferences">
      <strong>For you</strong>
      {user.city && <a href={'/?city=' + encodeURIComponent(user.city)}><MapPin size={14}/>{user.city}</a>}
      {user.interests.map(c => <a key={c} href={'/?category=' + encodeURIComponent(c)}>{c}</a>)}
    </nav>}
    <div className="heading" id="upcoming"><h2>Upcoming events</h2>
      {[...params.values()].some(Boolean) && <a href="/">Clear filters</a>}</div>
    {error && <p role="alert">{error}</p>}
    <div className="cards">{events.map(event =>
      <a key={event.id} href={'/events/' + event.id} className="event-card">
        <div className="art"><Artwork event={event}/><span>{event.category}</span></div>
        <div className="event-body">
          <p className="date"><CalendarDays size={16}/>{showtime(event)}</p>
          <h3>{event.title}</h3><p className="place"><MapPin size={16}/>{event.venue}, {event.city} {event.on_sale && '· ' + event.available + ' available'}</p>
          <footer><strong>{!event.on_sale ? 'Sales closed' : event.available ? 'From ' + money(event.from_paise) : 'No seats available'}</strong>
            <span>View event <ArrowUpRight size={17}/></span></footer>
        </div>
      </a>)}</div>
    {loading ? <p role="status">Loading events…</p> : next ? <button className="primary mt-6" onClick={() => load(next)}>Load more</button>
      : !events.length && !error && <p>No upcoming events match. <a href="/">Show all events</a></p>}
  </>
}

function SeatMap({event, seats, refresh, status}) {
  const {chosen, choose, hold, seconds, busy, message, login, uncertain, locked, retry, release,
    pay, pendingPayment, confirmed, reset}
    = useReservation(event, seats, refresh)
  const rows = groupRows(seats)
  function toggle(seat) {
    choose(old => toggleSeat(old, seat))
  }
  return <section className="seat-layout">
    <div className="panel">
      <h2>{confirmed ? 'Seat map' : hold ? 'Your held seats' : 'Choose seats'}</h2>
      <p className="muted" role="status">{status}</p>
      <div className="legend"><span>Available</span><span>Selected</span><span>Unavailable</span></div>
      <div className="stage">STAGE</div>
      <div className="seat-scroll">
        {[...rows].map(([key, row]) => <fieldset key={key}>
          <legend>{row[0].section} · Row {row[0].row}</legend>
          <div className="row-seats">{row.map((s, i) => {
            const label = s.row + s.number
            const description = [s.section, label, s.tier, money(s.price_paise), s.status].join(' · ')
            return <button key={s.id} aria-label={description} title={description}
              className={i && row[i-1].aisle !== s.aisle ? 'aisle' : ''}
              disabled={locked || !event.holds_open || s.status !== 'AVAILABLE'}
              aria-pressed={hold ? hold.event_seat_ids.includes(s.id) : chosen.some(item => item.id === s.id)} onClick={() => toggle(s)}>{label}</button>
          })}</div>
        </fieldset>)}
      </div>
    </div>
    <aside className="panel">
      {confirmed ? <div role="status">
        <h2>Booking confirmed</h2>
        <p className="muted">Your tickets are ready. No real money was charged.</p>
        <div className="actions"><a className="primary" href="/bookings">View my tickets</a>
          <button className="link" onClick={reset}>Book more seats</button></div>
      </div> : pendingPayment ? <>
        <h2>Checking payment</h2>
        <button disabled={busy} className="primary mt-4" onClick={() => pay()}>Check payment result</button>
      </> : hold ? <>
        <h2>{seconds ? 'Checkout' : 'Checking deadline'}</h2>
        <div className="countdown" role="timer" aria-label="Time remaining">
          {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
        </div>
        {hold.items.map((item,i) => <div key={i} className="picked">
          <span>{item.section} · {item.label}</span>{money(item.price_paise)}
        </div>)}
        <div className="picked"><span>Booking fee</span>{money(hold.fee_paise)}</div>
        <div className="heading"><strong>Total</strong><strong>{money(hold.total_paise)}</strong></div>
        <p className="muted">Demo payment only. No real money will be charged. Your hold ends when the timer reaches zero.</p>
        <div className="actions">
          <button disabled={busy || !seconds || login} className="primary w-full" onClick={() => pay('SUCCESS')}>
            Simulate payment · {money(hold.total_paise)}</button>
          <button disabled={busy || !seconds || login} className="secondary" onClick={() => pay('FAILED')}>Simulate failure</button>
          <button disabled={busy || !seconds || login} className="link" onClick={release}>Release seats</button>
        </div>
      </> : <>
      <h2>Your selection</h2>
      {!chosen.length && <p className="muted">Select a seat to see its price here.</p>}
      {chosen.map(s => <button className="picked" key={s.id} onClick={() => toggle(s)} aria-label={'Remove ' + s.section + ' ' + s.row + s.number}>
        <span>{s.section} · {s.row}{s.number} · {s.tier}</span>{money(s.price_paise)} <X size={15}/></button>)}
      <div className="heading" aria-live="polite"><strong>Subtotal</strong><strong>{money(subtotal(chosen))}</strong></div>
      {!event.holds_open && <p>New holds close five minutes before sales end.</p>}
      {chosen.length > 0 && <>
        <div className="picked"><span>Booking fee</span>{money(10000)}</div>
        <div className="heading"><strong>Total</strong><strong>{money(subtotal(chosen)+10000)}</strong></div>
        <div className="actions">
          {!uncertain && !login && <button className="primary" disabled={busy || !event.holds_open || chosen.length > 100} onClick={retry}>Hold for 5 minutes</button>}
          <button className="link" disabled={busy} onClick={() => choose([])}>Clear selection</button>
        </div>
        {chosen.length > 100 && <p>Select up to 100 seats.</p>}
      </>}
      </>}
      <p role="status" className="muted">{busy ? 'Checking your reservation…' : message}</p>
      {login && <a className="link" href={'/account?event=' + event.id}>Sign in to continue</a>}
      {uncertain && <button disabled={busy} className="primary mt-3" onClick={retry}>Resume reservation</button>}
    </aside>
  </section>
}

function Details({code}) {
  const [event, setEvent] = useState()
  const { seats, refresh, status } = useLiveSeats(event?.on_sale ? code : null)
  const [error, setError] = useState('')
  useEffect(() => {
    get('/' + code).then(data => {
      setEvent(data)
      document.title = data.title + ' · TicketFlow'
    }).catch(e => setError(e.message))
  }, [code])
  return <>
    <a href="/" className="back"><ArrowLeft size={16}/> All events</a>
    {error && <p role="alert">{error}</p>}
    {!event && !error && <p>Loading…</p>}
    {event && <>
      <section className="detail">
        <div className="art"><Artwork event={event}/></div>
        <div><p className="date">{event.category} · {showtime(event)} · {event.timezone}</p>
          <h1>{event.title}</h1>
          <p className="place"><MapPin size={16}/>{event.venue}, {event.city}</p>
          <p className="description">{event.description}</p>
          <p>{event.tiers.map(t => t.tier + ' ' + money(t.price_paise)).join('   ·   ')}</p>
        </div>
      </section>
      {seats ? <SeatMap event={event} seats={seats} refresh={refresh} status={status}/>
        : !error && <p role="status">{event.on_sale ? status : 'Sales closed'}</p>}
    </>}
  </>
}

export default function Catalog({code}) {
  return <main className="catalog"><Header/>{code ? <Details code={code}/> : <Explore/>}</main>
}
