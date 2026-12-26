import test from 'node:test'
import assert from 'node:assert/strict'
import { groupRows, subtotal, toggleSeat } from '../src/seats.js'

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
