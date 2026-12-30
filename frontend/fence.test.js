import assert from 'node:assert/strict'
import test from 'node:test'
import { validFence, insideFence } from './src/fence.js'

test('rejects incomplete, repeated, collinear and crossing corners', () => {
  for (const ring of [[], [[0,0], [1,0]], [[0,0], [1,0], [0,0]], [[0,0], [1,0], [2,0]],
    [[0,0], [2,2], [2,0], [0,2]]]) assert.equal(validFence(ring), false)
})
test('includes the boundary in either direction and respects concave areas', () => {
  const polygon = [[0,0], [4,0], [4,4], [2,2], [0,4]]
  for (const ring of [polygon, [...polygon].reverse()]) {
    assert.ok(validFence(ring))
    for (const p of [[0,0], [3,3], [1,1], [0,2]]) assert.ok(insideFence(ring, p))
    for (const p of [[2,3], [5,1]]) assert.ok(!insideFence(ring, p))
  }
})
