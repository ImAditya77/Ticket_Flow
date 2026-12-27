import test from 'node:test'
import assert from 'node:assert/strict'
import { groupRows, mergeSeats, remainingSeconds, subtotal, toggleSeat } from '../src/seats.js'

test('updates buffered during refresh win per seat and preserve map details', () => {
  const first = {id: 1, row: 'A', version: 3, status: 'AVAILABLE'}
  const second = {id: 2, row: 'B', version: 5, status: 'AVAILABLE'}
  const changes = [1, 2].map(id => ({id, version: 4, status: 'RESERVED'}))
  const map = mergeSeats([first, second], changes)
  assert.deepEqual(map, [{...first, version: 4, status: 'RESERVED'}, second])
  assert.deepEqual(mergeSeats(map, [first, {...second, status: 'BOOKED'}]), map)
})

test('countdown uses server time, survives reload and stops at the deadline', () => {
  const active = {received:5000, server_time:'2027-01-01T10:00:00Z', expires_at:'2027-01-01T10:05:00Z'}
  assert.equal(remainingSeconds(active,5000),300)
  assert.equal(remainingSeconds(active,304999),1)
  assert.equal(remainingSeconds(active,305000),0)
  assert.equal(remainingSeconds(active,999999),0)
  assert.equal(remainingSeconds({...active,server_time:'2027-01-01T10:04:30Z'},6000),29)
})

const gold = { id: 1, section: 'Main', row: 'A', number: 10, status: 'AVAILABLE', price_paise: 250000 }
const silver = { ...gold, id: 2, section: 'Balcony', price_paise: 100050 }

test('matching labels in separate sections remain distinct', () => {
  const rows = groupRows([gold, silver])
  assert.equal(rows.size, 2)
  assert.deepEqual([...rows.values()], [[gold], [silver]])
})

test('adding and removing seats maintains the exact subtotal in paise', () => {
  const one = toggleSeat([], gold)
  const both = toggleSeat(one, silver)
  assert.equal(subtotal(both), 350050)
  assert.equal(subtotal(toggleSeat(both, {...gold})), 100050)
  assert.equal(subtotal(toggleSeat(one, gold)), 0)
})

test('held, booked and blocked seats cannot be selected', () => {
  for (const status of ['RESERVED', 'BOOKED', 'UNAVAILABLE']) {
    assert.deepEqual(toggleSeat([gold], {...silver, status}), [gold])
  }
})
