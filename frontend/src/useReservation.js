import { useEffect, useRef, useState } from 'react'
import { remainingSeconds } from './seats'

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
      if (!token.current) token.current = (await send('auth/refresh', {method:'POST'})).access_token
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

  async function perform(method) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setMessage('')
    setLogin(false)
    setUncertain(false)
    try {
      if (method === 'POST' && !saved.current?.key) {
        remember({key:crypto.randomUUID(), ids:chosen.map(s => s.id)})
      }
      const savedRequest = saved.current
      const result = method === 'POST'
        ? await authenticated('reservations', {
          method, headers:{'Content-Type':'application/json', 'Idempotency-Key':savedRequest.key},
          body:JSON.stringify({event_id:event.id, event_seat_ids:savedRequest.ids}),
        })
        : await authenticated('reservations/' + savedRequest.code, {method})
      setChosen([])
      if (result.status === 'ACTIVE') {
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
      if (error.status === 401) {
        setLogin(true)
        setMessage('Sign in as a customer to continue.')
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
      perform('GET')
    } else if (state?.key) {
      saved.current = state
      setChosen(seats.filter(s => state.ids.includes(s.id)))
      setUncertain(true)
      setMessage('Resume your previous selection or clear it to start over.')
    }
  }, [storage])

  useEffect(() => {
    if (!hold) return
    const tick = () => {
      const left = remainingSeconds(hold, performance.now())
      setSeconds(left)
      if (!left) {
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
  }, [hold])

  function choose(change) {
    if (busy || hold || saved.current?.code) return
    remember(null)
    setMessage('')
    setLogin(false)
    setUncertain(false)
    setChosen(change)
  }

  return {chosen, choose, hold, seconds, busy, message, login, uncertain,
    locked: busy || !!hold || !!saved.current?.code,
    retry: () => perform(saved.current?.code ? 'GET' : 'POST'),
    release: () => perform('DELETE')}
}
