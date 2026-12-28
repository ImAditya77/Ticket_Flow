import { useEffect, useRef, useState } from 'react'
import { remainingSeconds } from './seats'
import { refreshSession } from './session'

async function send(path, options) {
  const response = await fetch('/api/' + path, { ...options, signal: AbortSignal.timeout(12000) })
  const data = await response.json()
  if (!response.ok) throw Object.assign(new Error(), {status: response.status, detail: data.detail})
  return data
}

export function useReservation(event, seats, refresh) {
  const storage = 'ticketflow:' + event.id
  const saved = useRef(null)
  const running = useRef(false)
  const token = useRef(null)
  const [chosen, setChosen] = useState([])
  const [hold, setHold] = useState(null)
  const [confirmed, setConfirmed] = useState(false)
  const [pendingPayment, setPendingPayment] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [login, setLogin] = useState(false)
  const [uncertain, setUncertain] = useState(false)

  function remember(value) {
    saved.current = value
    if (value) sessionStorage.setItem(storage, JSON.stringify(value))
    else sessionStorage.removeItem(storage)
  }

  async function loadSeats(keep = []) {
    const latest = await refresh()
    setChosen(latest.filter(s => keep.includes(s.id) && s.status === 'AVAILABLE'))
  }

  async function authenticated(path, options) {
    for (let i = 0; i < 2; i++) {
      if (!token.current) token.current = (await refreshSession()).access_token
      try {
        return await send(path, {...options, headers: {
          ...options.headers, Authorization: 'Bearer ' + token.current,
        }})
      } catch (error) {
        if (error.status !== 401 || i === 1) throw error
        token.current = null
      }
    }
  }

  async function perform(method, simulation) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setMessage('')
    setLogin(false)
    setUncertain(false)
    try {
      if (method === 'PAY' && !saved.current?.payment) {
        remember({...saved.current, payment: {key: crypto.randomUUID(), simulation}})
      }
      if (method === 'POST' && !saved.current?.key) {
        remember({key:crypto.randomUUID(), ids:chosen.map(s => s.id)})
      }
      const savedRequest = saved.current
      const payment = savedRequest.payment
      const result = method === 'PAY'
        ? await authenticated('bookings/confirm', {
          method: 'POST', headers: {'Content-Type':'application/json', 'Idempotency-Key':payment.key},
          body: JSON.stringify({reservation_id:savedRequest.code, simulation:payment.simulation}),
        })
        : method === 'POST'
        ? await authenticated('reservations', {
          method, headers:{'Content-Type':'application/json', 'Idempotency-Key':savedRequest.key},
          body:JSON.stringify({event_id:event.id, event_seat_ids:savedRequest.ids}),
        })
        : await authenticated('reservations/' + savedRequest.code, {method})
      setChosen([])
      setPendingPayment(false)
      if (result.status === 'CONFIRMED') {
        remember(null)
        setHold(null)
        setConfirmed(true)
        refresh().catch(() => {})
      } else if (result.status === 'FAILED') {
        remember({code:savedRequest.code})
        if (!hold) {
          const restored = await authenticated('reservations/' + savedRequest.code, {method:'GET'})
          if (restored.status !== 'ACTIVE') {
            remember(null)
            setConfirmed(restored.status === 'CONFIRMED')
            if (restored.status !== 'CONFIRMED') setMessage('This hold has ended. Choose seats again.')
            refresh().catch(() => {})
            return
          }
          const active = {...restored, received:performance.now()}
          setSeconds(remainingSeconds(active, active.received))
          setHold(active)
        }
        setMessage('Simulated payment failed. You can try again before the timer ends.')
      } else if (result.status === 'ACTIVE') {
        remember({code:result.id})
        const active = {...result, received:performance.now()}
        setSeconds(remainingSeconds(active, active.received))
        setHold(active)
      } else {
        remember(null)
        setHold(null)
        setMessage(result.status === 'EXPIRED' ? 'Your hold expired. Choose seats again.' : 'Seats released.')
        await loadSeats()
      }
    } catch (error) {
      if (error.status === 410) {
        remember(null)
        setPendingPayment(false)
        setHold(null)
        setMessage('Your hold expired. No payment was taken. Choose seats again.')
        refresh().catch(() => {})
      } else if (error.status === 401) {
        if (method === 'PAY') setPendingPayment(true)
        setLogin(true)
        setMessage('Sign in as a customer to continue.')
      } else if (method === 'PAY' && saved.current?.payment && (!error.status || error.status >= 500 || error.status === 429)) {
        setPendingPayment(true)
        setMessage('Payment result unknown. Check again to recover the same attempt.')
      } else if (method === 'PAY' && error.status === 409) {
        remember({code:saved.current.code})
        setPendingPayment(false)
        setMessage('Checkout unavailable. Refresh to check your reservation.')
        refresh().catch(() => {})
      } else if (error.status === 409 && error.detail?.code === 'SEAT_TAKEN') {
        const keep = saved.current.ids.filter(id => !error.detail.ids.includes(id))
        remember(null)
        setMessage(error.detail.seats.join(', ') + ' no longer available. No seats were held.')
        setChosen([])
        await loadSeats(keep).catch(() => setMessage('Reload to see current availability.'))
      } else if (!error.status || error.status >= 500 || error.status === 429) {
        setUncertain(Boolean(saved.current))
        setMessage(error.status === 429 ? 'Too many requests. Try again in a minute.'
          : saved.current ? 'Could not confirm the result. Retry to check the same request.'
          : 'Reload to update the seat map.')
      } else {
        remember(null)
        setPendingPayment(false)
        setHold(null)
        setMessage(error.detail === 'SALES_CLOSED' ? 'New holds have closed for this event.'
          : error.status === 403 ? 'Only active customer accounts can hold seats.'
          : error.status === 404 ? 'This hold is unavailable for your account.'
          : 'Check your selection and try again.')
      }
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  useEffect(() => {
    const state = JSON.parse(sessionStorage.getItem(storage) || 'null')
    if (state?.code) {
      saved.current = state
      perform(state.payment ? 'PAY' : 'GET')
    } else if (state?.key) {
      saved.current = state
      setChosen(seats.filter(s => state.ids.includes(s.id)))
      setUncertain(true)
      setMessage('Resume your previous selection or clear it to start over.')
    }
  }, [storage])

  useEffect(() => {
    if (!hold || pendingPayment || login) return
    const tick = () => {
      const left = remainingSeconds(hold, performance.now())
      setSeconds(left)
      if (!left && !running.current) {
        clearInterval(timer)
        perform('GET')
      }
    }
    const timer = setInterval(tick, 500)
    const wake = () => { if (!document.hidden) perform('GET') }
    document.addEventListener('visibilitychange', wake)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', wake)
    }
  }, [hold, pendingPayment, login])

  useEffect(() => {
    if (busy || hold || uncertain || !chosen.length) return
    const available = new Set(seats.filter(s => s.status === 'AVAILABLE').map(s => s.id))
    const remaining = chosen.filter(s => available.has(s.id))
    if (remaining.length !== chosen.length) {
      setChosen(remaining)
      setMessage('Unavailable seats were removed from your selection.')
    }
  }, [seats, chosen, busy, hold, uncertain])

  function choose(change) {
    if (busy || hold || saved.current?.code) return
    remember(null)
    setMessage('')
    setLogin(false)
    setUncertain(false)
    setChosen(change)
  }

  return {chosen, choose, hold, seconds, busy, message, login, uncertain, confirmed, pendingPayment,
    pay: simulation => perform('PAY', simulation),
    reset: () => setConfirmed(false),
    locked: busy || confirmed || !!hold || !!saved.current?.code,
    retry: () => perform(saved.current?.code ? 'GET' : 'POST'),
    release: () => perform('DELETE')}
}
