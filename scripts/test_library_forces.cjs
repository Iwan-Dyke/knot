const { test } = require('node:test');
const assert = require('node:assert/strict');
const createForces = require('../src/knot/presentation/library_forces.js');

/** @param {ArrayLike<number>} points @param {ArrayLike<number>} edges */
function run(points, edges, spacing = 100) {
  const positions = new Float32Array(points);
  const advance = createForces(positions, new Uint32Array(edges));
  /** @param {number} spacing */
  function settle(spacing) {
    for (let frame = 0; frame < 300; frame++) if (!advance(spacing)) return;
    assert.fail('Forces should come to rest without a permanent animation loop');
  }
  settle(spacing);
  return { advance, positions, settle };
}
/** @param {Float32Array} p @param {number} i @param {number} j */
const distance = (p, i, j) => Math.hypot(p[i * 2] - p[j * 2], p[i * 2 + 1] - p[j * 2 + 1]);
test('Spring length, spacing and drag affect both endpoints', () => {
  const pair = run([-1, 0, 1, 0], [0, 1]);
  const resting = distance(pair.positions, 0, 1);
  assert.ok(resting < 1.8 && resting > 0.3, 'A long connection draws endpoints together');
  pair.settle(150);
  assert.ok(distance(pair.positions, 0, 1) > resting * 1.35, 'Spacing changes the equilibrium');
  const before = pair.positions.slice();
  for (let i = 0; i < 12; i++) pair.advance(150, { index: 0, x: -1, y: -1 });
  assert.deepEqual([...pair.positions.slice(0, 2)], [-1, -1], 'Dragged endpoint stays pinned');
  assert.ok(pair.positions[3] < before[3] - 0.02, 'A connected neighbour responds to the pull');
  pair.settle(150);
  assert.notEqual(pair.positions[0], -1, 'The pin releases');
});

test('Coincident isolates separate deterministically', () => {
  const overlap = run([0, 0, 0, 0, 0, 0], [0, 0]);
  assert.ok(distance(overlap.positions, 0, 1) > 0.25, 'Even coincident isolates separate');
  assert.deepEqual(
    run([0, 0, 0, 0, 0, 0], [0, 0]).positions,
    overlap.positions,
    'Repeatable separation',
  );
});

test('Dragging a settled group leaves distant isolates still', () => {
  const islands = run([-0.9, 0, 0.2, 0, 0.9, 0.9], [0, 1]);
  const remote = islands.positions.slice(4);
  for (let i = 0; i < 15; i++) islands.advance(100, { index: 0, x: -0.9, y: -0.7 });
  assert.deepEqual(
    islands.positions.slice(4),
    remote,
    'Dragging a settled group leaves distant isolates still',
  );
});

test('A dense hub stays finite and leaves room for its spokes', () => {
  const hub = new Float32Array(2 * 513);
  const spokes = new Uint32Array(2 * 512);
  for (let i = 1; i <= 512; i++) {
    spokes[2 * i - 1] = i;
    hub[2 * i] = Math.cos(i * 2.4) * Math.sqrt(i / 512);
    hub[2 * i + 1] = Math.sin(i * 2.4) * Math.sqrt(i / 512);
  }
  const star = run(hub, spokes);
  assert.ok(star.positions.every((x) => Number.isFinite(x) && Math.abs(x) < 1.16));
  assert.ok(Math.max(...star.positions) > 0.45, 'A hub cannot collapse the network into one spot');
  assert.ok(
    Math.min(...Array.from({ length: 512 }, (_, i) => distance(star.positions, 0, i + 1))) > 0.025,
  );
});
