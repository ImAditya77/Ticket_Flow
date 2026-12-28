import { useEffect, useState } from 'react'
import { Header, showtime, money } from './Catalog'
import Operations from './Operations'

function localInput(value) {
  if (!value) return ''
  const d = new Date(value)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function VenueForm({save}) {
  const [rows, setRows] = useState([0])
  return <form className="panel" onSubmit={e => {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    save({ name:data.get('name'), city:data.get('city'), timezone:data.get('timezone'),
      rows:rows.map(i => ({
        section:data.get('section'+i), label:data.get('label'+i),
        count:Number(data.get('count'+i)), aisle_after:Number(data.get('aisle'+i)) || null,
      })) })
  }}>
    <h2>New venue</h2>
    <div className="staff-grid">
      <label>Venue name<input name="name" required /></label>
      <label>City<input name="city" required /></label>
      <label>Time zone<input name="timezone" required defaultValue="Asia/Kolkata"/></label>
    </div>
    {rows.map(i => <div className="staff-grid" key={i}>
      <label>Section<input name={'section'+i} required defaultValue="Main"/></label>
      <label>Row<input name={'label'+i} required maxLength={16} defaultValue={i < 26 ? String.fromCharCode(65+i) : String(i+1)}/></label>
      <label>Seats<input name={'count'+i} type="number" min="1" max="200" required defaultValue="12"/></label>
      <label>Aisle after seat (optional)<input name={'aisle'+i} type="number" min="1"/></label>
    </div>)}
    <div className="actions">
      <button type="button" className="secondary" onClick={() => setRows([...rows, rows.length])}>Add row</button>
      {rows.length>1 && <button type="button" className="link" onClick={() => setRows(rows.slice(0,-1))}>Remove last row</button>}
      <button className="primary">Create venue</button>
    </div>
  </form>
}

function Editor({event, venues, save}) {
  return <form className="panel" onSubmit={e => {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    data.venue_id = Number(data.venue_id)
    data.banner_url ||= null
    for (const field of ['starts_at','sales_close_at']) data[field] = new Date(data[field]).toISOString()
    save(data)
  }}>
    <h2>{event.id ? 'Edit draft' : 'New event'}</h2>
    <div className="staff-grid">
      <label>Title<input name="title" defaultValue={event.title} required/></label>
      <label>Category<input name="category" defaultValue={event.category} required/></label>
      <label>Venue<select name="venue_id" defaultValue={event.venue_id} required>
        {venues.map(v => <option value={v.id} key={v.id}>{v.name} · {v.city}</option>)}
      </select></label>
    </div>
    {event.id && <p>Changing the venue clears this draft’s seat settings.</p>}
    <label>About the event and entry rules<textarea name="description" defaultValue={event.description} required/></label>
    <label>Banner URL (optional)<input name="banner_url" type="url" placeholder="https://" defaultValue={event.banner_url}/></label>
    <p className="muted">Enter times in {Intl.DateTimeFormat().resolvedOptions().timeZone}.</p>
    <div className="staff-grid">
      <label>Showtime<input type="datetime-local" name="starts_at" defaultValue={localInput(event.starts_at)} required/></label>
      <label>Sales close<input type="datetime-local" name="sales_close_at" defaultValue={localInput(event.sales_close_at)} required/></label>
    </div>
    <button className="primary">Save draft and configure seats</button>
  </form>
}

function Pricing({event, seats, save}) {
  const [blocked, setBlocked] = useState(new Set(seats.filter(s => s.status === 'UNAVAILABLE').map(s => s.seat_id)))
  const groups = Object.values(Object.groupBy(seats, s => JSON.stringify([s.section,s.row,s.tier,s.price_paise])))
  return <form className="panel" onSubmit={e => {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    save(groups.flatMap((group, i) => group.map(s => ({
      seat_id:s.seat_id, tier:data.get('tier'+i), blocked:blocked.has(s.seat_id),
      price_paise: Math.round(Number(data.get('price'+i))*100),
    }))))
  }}>
    <h2>{event.title} · Seating</h2>
    <p className="muted">Select a seat to block or unblock it. Crossed-out seats are excluded from sales.</p>
    {groups.map((group,i) => <fieldset key={i} className="mt-6">
      <legend>{group[0].section} · Row {group[0].row}</legend>
      <div className="staff-grid">
        <label>Tier<input name={'tier'+i} required defaultValue={group[0].tier || 'Standard'}/></label>
        <label>Price (₹)<input type="number" name={'price'+i} min="0" step="0.01" required defaultValue={(group[0].price_paise ?? 50000)/100}/></label>
      </div>
      <div className="actions">{group.map((seat,j) =>
        <button className={'layout-toggle ' + (j && group[j-1].aisle !== seat.aisle ? 'aisle' : '')} key={seat.seat_id}
          type="button" aria-pressed={blocked.has(seat.seat_id)} onClick={() => {
            const next = new Set(blocked)
            if (next.has(seat.seat_id)) next.delete(seat.seat_id)
            else next.add(seat.seat_id)
            setBlocked(next)
          }}>{seat.row}{seat.number}</button>)}</div>
    </fieldset>)}
    <button className="primary mt-6">Save seats · {seats.length-blocked.size} available</button>
  </form>
}

export default function Staff({api, admin}) {
  const [events,setEvents] = useState([])
  const [venues,setVenues] = useState([])
  const [page,setPage] = useState({mode:'list'})
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [note,setNote] = useState('')
  async function run(task) {
    setError('')
    setNote('')
    setBusy(true)
    try { await task() } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  async function list(message) {
    setEvents(await api('manage/events'))
    setVenues(await api('venues'))
    setPage({mode:'list'})
    setNote(message)
  }
  useEffect(() => { run(() => list('')) }, [])

  async function configure(event) {
    const seats = await api('venues/' + event.venue_id + '/seats')
    const inventory = await api('manage/events/' + event.id + '/inventory')
    const byId = new Map(inventory.map(s => [s.seat_id,s]))
    setPage({mode:'pricing', event, seats:seats.map(s => byId.get(s.seat_id) || {...s, status:inventory.length ? 'UNAVAILABLE' : 'AVAILABLE'})})
  }

  return <main className="catalog">
    <Header />
    <div className="heading"><h2>{admin ? 'Event review & management' : 'My events'}</h2>
      {page.mode !== 'list' && <button disabled={busy} className="link" onClick={() => run(() => list(''))}>Back to events</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    <p role="status">{busy ? 'Working…' : note}</p>
    <fieldset disabled={busy} className="staff mt-4 min-w-0">
      {page.mode === 'gate' && <Operations event={page.event} api={api}/>}
      {page.mode === 'venue' && <VenueForm save={data => run(async () => {
        await api('venues','POST',data)
        await list('Venue created.')
      })}/>}
      {page.mode === 'edit' && <Editor event={page.event} venues={venues} save={data => run(async () => {
        const id = page.event.id
        const result = await api(id ? 'events/'+id : 'events', id ? 'PUT' : 'POST',data)
        await configure({...data,id:result.id})
      })}/>}
      {page.mode === 'pricing' && <Pricing event={page.event} seats={page.seats} save={data => run(async () => {
        await api('events/'+page.event.id+'/inventory','PUT',data)
        await list('Seats saved. Submit your draft when ready.')
      })}/>}
      {page.mode === 'list' && <>
        <div className="actions">
          <button className="primary" disabled={!venues.length} onClick={() => setPage({mode:'edit',event:{}})}>New event</button>
          <button className="secondary" onClick={() => setPage({mode:'venue'})}>New venue</button>
        </div>
        {events.map(event => <article className="panel" key={event.id}>
          <p className="date">{event.status} · {showtime(event)} · {event.timezone}</p>
          <h3>{event.title}</h3>
          <p>{event.venue}, {event.city} · {event.category}</p>
          <p className="description">{event.description}</p>
          {event.reason && <p>Review feedback — {event.reason}</p>}
          {event.status === 'PUBLISHED' && <div className="actions">
            <button className="primary" onClick={() => setPage({mode:'gate',event})}>Sales & entry</button>
            <a className="link" href={'/events/'+event.id}>View event</a>
          </div>}
          {['DRAFT','REJECTED'].includes(event.status) && <div className="actions">
            <button className="secondary" onClick={() => setPage({mode:'edit',event})}>Edit draft</button>
            <button className="secondary" onClick={() => run(() => configure(event))}>Seats & prices</button>
            <button className="primary" onClick={() => run(async () => {
              await api('events/'+event.id+'/submit','POST')
              await list('Submitted for review.')
            })}>Submit for review</button>
          </div>}
          {admin && event.status === 'SUBMITTED' && <Review event={event} api={api} run={run} list={list}/>}
        </article>)}
      </>}
    </fieldset>
  </main>
}

function Review({event,api,run,list}) {
  const [seats,setSeats] = useState(null)
  if (!seats) return <button className="secondary" onClick={() => run(async () =>
    setSeats(await api('manage/events/'+event.id+'/inventory')))}>Review seats and prices</button>
  return <form onSubmit={e => {
    e.preventDefault()
    const reason = new FormData(e.currentTarget).get('reason')
    const decision = e.nativeEvent.submitter.value
    run(async () => {
      await api('admin/events/'+event.id+'/review','POST',{decision,reason})
      await list(decision === 'PUBLISH' ? 'Published.' : 'Returned for changes.')
    })
  }}>
    {Object.values(Object.groupBy(seats,s => JSON.stringify([s.section,s.tier,s.price_paise]))).map((group,i) =>
      <p key={i}>{group[0].section} · {group[0].tier} · {money(group[0].price_paise)} · {group.filter(s => s.status==='AVAILABLE').length} of {group.length} sellable</p>)}
    <label>Review reason<input name="reason" required maxLength="1000"/></label>
    <div className="actions">
      <button className="secondary" value="REJECT">Return for changes</button>
      <button className="primary" value="PUBLISH">Publish</button>
    </div>
  </form>
}
