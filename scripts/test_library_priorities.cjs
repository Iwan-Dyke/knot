const { test } = require('node:test');
const assert = require('node:assert/strict');
const {
  automatic,
  recommendations,
  plan,
  describe,
} = require('../src/knot/presentation/library_map_priorities.js');
const { view, place } = require('../src/knot/presentation/library_map_layout.js');

test('Guides count distinct neighbours in each eligible group and identify links between them', () => {
  const stars = [0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 6, 7, 6, 8, 6, 9, 6, 10, 6, 11];
  /** @param {number[]} endpoints */
  const find = (endpoints) => automatic({ count: 14, pairs: Uint32Array.from(endpoints) });
  const connected = [...stars, 1, 12, 7, 12];
  const signals = find(connected);
  assert.deepEqual(signals, { hubs: [0, 6], bridges: [7, 12] });
  assert.deepEqual(find([...connected, 7, 12, 12, 7, 13, 13]), signals);
  assert.deepEqual(find(stars), { hubs: [0, 6], bridges: [] });
  assert.deepEqual(find([1, 2, 1, 3, 3, 1, 1, 2, 1, 1]), { hubs: [], bridges: [] });
  assert.deepEqual(find([1, 2, 1, 3, 1, 4]), { hubs: [1], bridges: [] });
});

test('Normal suppresses a suggestion, a saved level replaces it and Default restores it', () => {
  const suggested = recommendations(['a', 'b', 'c'], { hubs: [0, 1], bridges: [1, 2] });
  assert.equal(plan({ automatic: false, records: {} }, suggested).size, 0);
  const original = plan({ automatic: true, records: {} }, suggested);
  assert.equal(describe(original.get('b')), 'Landmark · Cluster hub linking groups');
  assert.equal(describe(original.get('c')), 'Important · Links groups');
  const records = /** @type {const} */ ({
    a: 'normal',
    b: 'important',
    c: 'landmark',
    isolated: 'landmark',
  });
  const saved = plan({ automatic: true, records }, suggested);
  assert.equal(saved.has('a'), false);
  assert.deepEqual(saved.get('b'), { level: 'important', reason: 'saved' });
  assert.deepEqual(saved.get('c'), { level: 'landmark', reason: 'saved' });
  assert.deepEqual(saved.get('isolated'), saved.get('c'));
  assert.deepEqual(plan({ automatic: false, records }, suggested), saved);
  assert.deepEqual(plan({ automatic: true, records: {} }, suggested), original);
});

// A narrow map with room for four names at Overview and six at the next step.
/** @param {number} radius @param {number} [count] */
function frame(radius, count = 8) {
  const ids = Array.from({ length: count }, (_, i) => 'n' + i);
  const regions = new Map([['all', { key: 'all', title: 'All', parent: null, ids, children: [] }]]);
  /** @type {MapPoints} */
  const points = new Map(
    ids.map((id, index) => [
      id,
      {
        id,
        rank: index,
        index,
        weight: 1,
        note: false,
        x: ((index % 4) - 1.5) * 0.42,
        y: index % 8 < 4 ? -0.4 : 0.4,
      },
    ]),
  );
  return view(360, 360, { x: 0, y: 0, radius }, { regions, grids: [] }, points, true);
}

/** @type {LabelOptions} */
const options = {
  selected: null,
  neighbours: new Map(),
  measure: (ids) => new Map(ids.map((id) => [id, { w: 38, h: 20 }])),
};

test('Landmarks lead at Overview, Important names from the next zoom, within the same budget', () => {
  const original = place(frame(1), options).saved;
  assert.deepEqual(
    original.slots.map(({ id }) => id),
    ['n0', 'n1', 'n2', 'n3'],
  );
  const priorities = plan(
    { automatic: true, records: { n7: 'important', n6: 'landmark', absent: 'landmark' } },
    new Map([
      ['n5', 'hub'],
      ['n4', 'bridge'],
    ]),
  );
  const weighted = { ...options, priorities };
  const overview = place(frame(1), weighted, original).saved;
  assert.deepEqual(
    overview.slots.map(({ id }) => id),
    ['n6', 'n5', 'n0', 'n1'],
  );
  const zoom = place(frame(1 / 1.15), weighted, overview).saved;
  assert.deepEqual(
    zoom.slots.map(({ id }) => id),
    ['n6', 'n5', 'n7', 'n4', 'n0', 'n1'],
  );
  assert.deepEqual(
    place(frame(1), weighted, zoom).saved,
    overview,
    'Important names lose their priority on returning to Overview',
  );
  assert.deepEqual(
    place(frame(1), options, overview).saved,
    original,
    'A restored camera cannot revive a cleared promotion',
  );
  const active = { ...weighted, selected: 'n2', aim: { id: 'n3', x: 0, y: 0 }, hovered: 'n1' };
  assert.deepEqual(
    place(frame(1), active, zoom).shown.map(({ id }) => id),
    ['n2', 'n3', 'n1', 'n6'],
  );
});

test('A saved landmark survives spatial sampling of thousands of higher-ranked marks', () => {
  const dense = frame(1, 15000);
  const priorities = plan(
    { automatic: true, records: { n14999: 'landmark' } },
    new Map([...dense.points.keys()].map((id) => [id, 'hub'])),
  );
  const before = structuredClone(dense.points);
  const { shown } = place(dense, { ...options, priorities });
  assert.equal(shown[0].id, 'n14999');
  assert.equal(shown.length, 4);
  assert.deepEqual(dense.points, before);
});
