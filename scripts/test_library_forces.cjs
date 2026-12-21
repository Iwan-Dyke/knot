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

// Every fourth mark belongs to the same group. The four hubs also form a
// chain, so connected components alone cannot separate these neighbourhoods.
function interleaved() {
  const groups = 4,
    size = 16,
    count = groups * size;
  const points = new Float32Array(count * 2);
  const edges = [];
  for (let hub = 0; hub < count; hub += size) {
    if (hub) edges.push(hub - size, hub);
    for (let i = 0; i < size; i++) {
      if (i) edges.push(hub, hub + i);
      if (i > 1) edges.push(hub + i, hub + i - 1);
      const angle = ((i * groups + hub / size) * 2 * Math.PI) / count;
      points[2 * (hub + i)] = 0.75 * Math.cos(angle);
      points[2 * (hub + i) + 1] = 0.75 * Math.sin(angle);
    }
  }
  return { points, links: new Uint32Array(edges), size, count };
}

test('Live network separates interleaved groups while keeping every record in frame', () => {
  const { points, links, size, count } = interleaved();
  for (const aspect of [0.75, 1, 2.24]) {
    const p = points.slice();
    const step = createForces(p, links, { aspect });
    let frames = 0,
      moving = true;
    while (moving) {
      moving = step(100);
      frames++;
      assert.ok(frames <= 240, 'The worker must be able to stop');
      assert.ok(
        p.every((v) => Math.abs(v) < 1 / 0.86),
        'A mark moved outside the overview',
      );
    }
    assert.ok(frames > 10);
    assert.notDeepEqual(p, points);

    // Measure nearest neighbours in projected screen space. Allow a few
    // records at a bridge to be closer to a different group.
    let mixed = 0;
    for (let i = 0; i < count; i++) {
      let nearest = -1,
        distance = Infinity;
      for (let j = 0; j < count; j++) {
        if (i === j) continue;
        const d = Math.hypot((p[2 * i] - p[2 * j]) * aspect, p[2 * i + 1] - p[2 * j + 1]);
        if (d < distance) {
          nearest = j;
          distance = d;
        }
      }
      if (Math.floor(i / size) !== Math.floor(nearest / size)) mixed++;
    }
    assert.ok(mixed <= 2, `${mixed} of ${count} marks nearer another group at aspect ${aspect}`);
  }
});

test('Grouping gives a neighbour one vote despite parallel links and self references', () => {
  const plan = require('../src/knot/presentation/library_clusters.js');
  const { points, links, size, count } = interleaved();
  const withIsolate = new Float32Array(points.length + 2);
  withIsolate.set(points);
  const extra = Array.from({ length: 100 }, () => [
    size,
    0,
    0,
    size,
    size,
    size,
    count,
    count,
  ]).flat();
  const repeated = new Uint32Array([...links, ...extra]);
  const original = repeated.slice();
  const groups = plan(withIsolate, repeated, 1, 1);
  assert.deepEqual(groups, plan(withIsolate, links, 1, 1));
  assert.deepEqual(repeated, original);
  assert.equal(groups[count], undefined);
  for (let hub = 0; hub < count; hub += size) {
    assert.equal(groups[hub].size, size);
    for (let i = 1; i < size; i++) assert.equal(groups[hub + i], groups[hub]);
    if (hub) assert.notEqual(groups[hub], groups[hub - size]);
  }
});

test('A sparse chain stays intact without inventing hubs', () => {
  const plan = require('../src/knot/presentation/library_clusters.js');
  const links = Uint32Array.from({ length: 126 }, (_, i) => Math.ceil(i / 2));
  const groups = plan(new Float32Array(128), links, 1, 1);
  assert.equal(new Set(groups).size, 1);
  assert.equal(groups[0].size, 64);
});

test('A worker restarted mid-flight keeps each group in place and finishes cooling', () => {
  const { points: seeds, links } = interleaved();
  const aspect = 2.24;
  const full = seeds.slice();
  const advance = createForces(full, links, { aspect });
  const openingStep = 120;
  for (let i = 0; i < openingStep; i++) assert.ok(advance(100));
  const resumed = full.slice();
  const resume = createForces(resumed, links, { seeds, aspect, openingStep });
  let frames = 0;
  while (advance(100)) assert.ok(++frames < 240);
  frames = 0;
  while (resume(100)) assert.ok(++frames < 240 - openingStep);
  assert.ok(
    resumed.every((value, i) => Math.abs(value - full[i]) < 0.05),
    'Restarting the worker should not swap the destinations of two groups',
  );
});

test('Contact across a cell boundary is symmetric in all directions', () => {
  const distances = [];
  for (let i = 0; i < 8; i++) {
    const x = Math.cos((i * Math.PI) / 4) * 0.32,
      y = Math.sin((i * Math.PI) / 4) * 0.32;
    const p = new Float32Array([-x, -y, x, y]);
    const advance = createForces(p, new Uint32Array());
    advance(100);
    assert.ok(distance(p, 0, 1) > 0.64);
    assert.ok(Math.abs(p[0] + p[2]) < 1e-6 && Math.abs(p[1] + p[3]) < 1e-6);
    distances.push(distance(p, 0, 1));
  }
  assert.ok(Math.max(...distances) - Math.min(...distances) < 1e-6);
});

test('A network of isolated records separates without needing a group', () => {
  const points = new Float32Array(50);
  for (let i = 0; i < 25; i++) {
    points[2 * i] = 0.21 * ((i % 5) - 2);
    points[2 * i + 1] = 0.21 * (Math.floor(i / 5) - 2);
  }
  const { positions } = run(points, []);
  assert.ok(distance(positions, 0, 1) > distance(points, 0, 1));
  assert.ok(positions.every((v) => Number.isFinite(v) && Math.abs(v) < 1));
});
