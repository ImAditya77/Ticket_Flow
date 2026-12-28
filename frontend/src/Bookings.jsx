import { useEffect, useState } from 'react'
import { ArrowLeft, Download } from 'lucide-react'
import { Header, money, showtime } from './Catalog'

function TicketRow({ticket, api}) {
  const [qr, setQr] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function open(download) {
    if (qr && !download) return setQr('')
    setBusy(true)
    setError('')
    try {
      const data = await api('tickets/' + ticket.id + (download ? '/download' : ''))
      if (download) {
        const link = document.createElement('a')
        link.href = URL.createObjectURL(data)
        link.download = 'TicketFlow-' + ticket.id + '.pdf'
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 30000)
      } else if (data.qr_svg) {
        setQr('data:image/svg+xml;charset=utf-8,' + encodeURIComponent(data.qr_svg))
      } else setError('This ticket is no longer active.')
    } catch {
      setError('Could not open this ticket. Please try again.')
    } finally {
      setBusy(false)
    }
  }
  return <div className="border-t border-dashed border-slate-300 py-3">
    <div className="flex flex-wrap gap-3 items-center">
      <strong className="grow">{ticket.section} · {ticket.label}</strong>
      {ticket.status === 'VALID' ? <>
        <button className="link" disabled={busy} aria-expanded={!!qr} onClick={() => open(false)}>
          {qr ? 'Hide QR' : 'Show QR'}</button>
        <button className="secondary flex items-center gap-2" disabled={busy} onClick={() => open(true)}>
          <Download size={15}/> Download PDF</button>
      </> : <span>{ticket.status}</span>}
    </div>
    {qr && <img className="mx-auto w-52" alt={'Entry QR for seat ' + ticket.label} src={qr}/>}
    {error && <p role="alert">{error}</p>}
  </div>
}

function CancelBooking({item, api, onCancelled}) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (item.status === 'CANCELLED') return <p role="status">Simulated payment reversed. All tickets are void.</p>
  if (Date.parse(item.starts_at) <= Date.now() || item.tickets.some(t => t.status !== 'VALID')) return null
  if (!confirm) return <button className="link mt-4" onClick={() => setConfirm(true)}>Cancel booking</button>
  async function cancel() {
    setBusy(true)
    setError('')
    try {
      const result = await api('bookings/' + item.booking_id + '/cancel', 'POST')
      if (result.status !== 'CANCELLED') throw new Error()
      onCancelled()
    } catch (e) {
      setError(e.status === 409 ? e.message : 'Cancellation unconfirmed. Retry or reload to check your booking.')
    } finally {
      setBusy(false)
    }
  }
  return <div className="mt-4 rounded-xl bg-rose-50 p-4">
    <strong>Cancel the entire booking?</strong>
    <p>This releases all {item.tickets.length} seats, voids every QR code and reverses the simulated {money(item.total_paise)} payment.</p>
    {error && <p role="alert">{error}</p>}
    <div className="actions">
      <button className="secondary" disabled={busy} onClick={() => setConfirm(false)}>Keep booking</button>
      <button className="rounded-xl bg-rose-700 px-4 py-3 text-white" disabled={busy} onClick={cancel}>Confirm cancellation</button>
    </div>
  </div>
}

export default function Bookings({api}) {
  const [items, setItems] = useState([])
  const [next, setNext] = useState(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState(false)
  async function load() {
    setBusy(true)
    setError(false)
    try {
      const result = await api('bookings/me' + (next ? '?before=' + next : ''))
      setItems(previous => [...previous, ...result.items])
      setNext(result.next)
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => { load() }, [])
  return <main className="catalog">
    <Header/>
    <a className="back" href="/"><ArrowLeft size={16}/> All events</a>
    <div className="mx-auto max-w-3xl">
      <h1 className="text-3xl font-bold my-6">My bookings</h1>
      {['Upcoming', 'Past'].map(group => {
        const rows = items.filter(item => (Date.parse(item.starts_at) > Date.now()) === (group === 'Upcoming'))
        return rows.length > 0 && <section key={group}>
        <h2 className="mb-4">{group}</h2>
        {rows.map(item => <article key={item.booking_id} className="panel mb-5">
        <div className="date">{item.status} · {money(item.total_paise)}</div>
        <h2 className="mt-2">{item.title}</h2>
        <p className="mt-2">{showtime(item)} · {item.timezone} · {item.venue}</p>
        <p className="text-sm text-slate-500 mt-2 mb-5 break-all">Booking {item.booking_id}</p>
        {item.tickets.map(ticket => <TicketRow key={ticket.id + ticket.status} ticket={ticket} api={api}/>)}
        <CancelBooking item={item} api={api} onCancelled={() => setItems(previous =>
          previous.map(row => row.booking_id !== item.booking_id ? row : {
            ...row, status:'CANCELLED', tickets:row.tickets.map(t => ({...t, status:'VOID'})),
          }))}/>
        </article>)}
        </section>
      })}
      {busy && <p role="status">Loading bookings…</p>}
      {error && <p role="alert">Could not load bookings.</p>}
      {!busy && (error || next) && <button className="secondary" onClick={load}>{error ? 'Retry' : 'Load more'}</button>}
      {!busy && !error && !items.length && <p>Your confirmed tickets will appear here.</p>}
    </div>
  </main>
}
