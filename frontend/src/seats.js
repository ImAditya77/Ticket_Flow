export function mergeSeats(seats, changes) {
  const latest = new Map(changes.map(change => [change.id, change]))
  return seats.map(seat => {
    const next = latest.get(seat.id)
    return next && next.version > seat.version
      ? { ...seat, status: next.status, version: next.version }
      : seat
  })
}

export function remainingSeconds(hold, current) {
  const duration = Date.parse(hold.expires_at) - Date.parse(hold.server_time)
  return Math.max(0, Math.ceil((duration - (current - hold.received)) / 1000))
}

export function toggleSeat(selected, seat) {
  if (seat.status !== 'AVAILABLE') return selected
  return selected.some(item => item.id === seat.id)
    ? selected.filter(item => item.id !== seat.id)
    : [...selected, seat]
}

export function subtotal(selected) {
  return selected.reduce((sum, seat) => sum + seat.price_paise, 0)
}

export function groupRows(seats) {
  const rows = new Map()
  for (const seat of seats) {
    const key = JSON.stringify([seat.section, seat.row])
    if (!rows.has(key)) rows.set(key, [])
    rows.get(key).push(seat)
  }
  return rows
}
