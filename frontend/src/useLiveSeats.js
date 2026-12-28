import { useEffect, useRef, useState } from 'react'
import { mergeSeats } from './seats'

export function useLiveSeats(code) {
  const [seats, setSeats] = useState()
  const [status, setStatus] = useState('Connecting…')
  const refresh = useRef()

  useEffect(() => {
    if (!code) return
    let current, socket, retry, handshake, stopped = false
    let delay = 1000
    const pending = new Map()

    async function snapshot() {
      const source = socket
      try {
        const response = await fetch('/api/events/' + code + '/seats', {
          signal: AbortSignal.timeout(10000), cache: 'no-store',
        })
        if (!response.ok) throw new Error('Seat map unavailable')
        const rows = await response.json()
        if (stopped) return rows
        current = current ? mergeSeats(current, rows) : mergeSeats(rows, [...pending.values()])
        pending.clear()
        setSeats(current)
        if (source === socket && source.readyState === WebSocket.OPEN) setStatus('Live updates on')
        return current
      } catch (error) {
        if (!stopped) setStatus('Could not refresh seats. Retrying…')
        throw error
      }
    }
    refresh.current = snapshot
    const sync = () => snapshot().catch(() => {})

    function connect() {
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      socket = new WebSocket(protocol + '//' + location.host + '/ws/events/' + code)
      handshake = setTimeout(() => socket.close(), 8000)
      socket.onopen = () => {
        clearTimeout(handshake)
        delay = 1000
        sync()
      }
      socket.onmessage = ({data}) => {
        const message = JSON.parse(data)
        if (message.event_id !== code || message.event !== 'seat_status_updated') return
        if (!current) {
          for (const change of message.changes) {
            if ((pending.get(change.id)?.version ?? -1) < change.version) pending.set(change.id, change)
          }
        } else {
          current = mergeSeats(current, message.changes)
          setSeats(current)
        }
      }
      socket.onclose = () => {
        clearTimeout(handshake)
        if (stopped) return
        setStatus('Reconnecting to live updates…')
        if (!current) sync()
        retry = setTimeout(connect, delay)
        delay = Math.min(delay * 2, 15000)
      }
    }

    connect()
    const timer = setInterval(sync, 30000)
    window.addEventListener('focus', sync)
    return () => {
      stopped = true
      clearTimeout(handshake)
      clearTimeout(retry)
      clearInterval(timer)
      window.removeEventListener('focus', sync)
      socket.close()
    }
  }, [code])

  return { seats, status, refresh: () => refresh.current() }
}
