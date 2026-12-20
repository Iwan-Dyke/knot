const assert = require('node:assert/strict');
const { build, project } = require('../src/knot/presentation/library_map_model.js');
const nodes = Array.from({ length: 121 }, (_, i) => ({ id: 'n' + i, title: 'Record ' + i }));
const edges = nodes.slice(1, -2).map((n, i) => ({ id: 'e' + i, from: 'n0', to: n.id }));
edges.push({ id: 'reverse', from: 'n1', to: 'n0' }, { id: 'loop', from: 'n1', to: 'n1' });
const tree = build(nodes, edges);
const root = project(tree, 'all', nodes, edges);
assert.ok(root.groups.length <= 9);
assert.equal(root.isolated, 2);
assert.equal(
  root.groups.reduce((sum, g) => sum + g.count, 0),
  nodes.length,
);
assert.equal(root.bundles.flatMap((b) => b.edges).length, edges.length);
assert.equal(tree.leaf.size, nodes.length);
for (const record of nodes) {
  const region = tree.leaf.get(record.id);
  assert.ok(project(tree, region, nodes, edges).groups.some((g) => g.record === record.id));
}
assert.deepEqual([...build([...nodes].reverse(), [...edges].reverse()).leaf], [...tree.leaf]);
const filtered = project(tree, 'all', nodes.slice(-2), []);
assert.equal(
  filtered.groups.reduce((n, g) => n + g.count, 0),
  2,
);
assert.equal(filtered.isolated, 2);
console.log('Map coverage, direction-preserving bundles, stable regions and filters passed');
const geography = tree.positions;
assert.equal(geography.size, nodes.length);
for (const region of tree.regions.values()) {
  const landmark = geography.get(region.ids[0]);
  assert.equal(landmark.x, region.x);
  assert.equal(landmark.y, region.y);
  for (const child of region.children) assert.ok(child.radius < region.radius);
}
const reversed = build([...nodes].reverse(), [...edges].reverse());
assert.deepEqual([...geography], [...reversed.positions]);
assert.equal(new Set([...geography.values()].map((p) => [p.x, p.y].join(','))).size, nodes.length);
const triangle = nodes.slice(0, 3);
const layout = (links) => build(triangle, links).positions;
const distance = (positions, a, b) =>
  Math.hypot(positions.get(a).x - positions.get(b).x, positions.get(a).y - positions.get(b).y);
const pairs = [
  { from: 'n0', to: 'n1' },
  { from: 'n0', to: 'n2' },
  { from: 'n1', to: 'n2' },
];
assert.ok(
  distance(layout([...pairs, ...Array(20).fill(pairs[0])]), 'n0', 'n1') <
    distance(layout(pairs), 'n0', 'n1'),
);

// Zoom is continuous. A band controls only how many names the viewport can
// support. A small reversal must not remove newly revealed names.
const { place, intersects, levelFor } = require('../src/knot/presentation/library_map_layout.js');
assert.equal(levelFor(1, 0), 0);
assert.equal(levelFor(0.9, 0), 1);
assert.equal(levelFor(0.94, 1), 1);
assert.equal(levelFor(1, 1), 0);

const points = nodes.map((record, rank) => ({
  ...geography.get(record.id),
  id: record.id,
  rank,
  linked: rank > 0,
  note: rank % 2 === 1,
}));
const home = { x: 0, y: 0, radius: 1 };
for (const [width, height] of [
  [1160, 500],
  [358, 366],
  [288, 312],
]) {
  const frame = {
    width,
    height,
    points,
    selected: 'n0',
    measure: () => ({ w: Math.min(width * 0.4, 146), h: 36 }),
  };
  const initial = place(frame, home);
  assert.equal(initial.shown[0].id, 'n0');
  assert.equal(initial.grouped + initial.shown.length, points.length);
  assert.ok(initial.shown.length >= 3 && initial.grouped > 0);
  const closer = place(frame, { ...home, radius: 0.9 }, initial.saved);
  assert.ok(closer.shown.some((p) => !initial.shown.some((q) => p.id === q.id)));
  assert.ok(closer.shown.length <= initial.shown.length + 2);
  const restored = place(frame, { ...home, radius: 0.9 }, structuredClone(closer.saved));
  assert.deepEqual(restored.shown, closer.shown);
  for (const scene of [initial, closer, restored]) {
    for (const [i, a] of scene.shown.entries()) {
      assert.ok(
        a.box.left >= 0 && a.box.right <= width && a.box.top >= 0 && a.box.bottom <= height,
      );
      for (const b of scene.shown.slice(i + 1)) assert.ok(!intersects(a.box, b.box));
    }
  }
}
console.log('Continuous map grouping, hysteresis, spacing and restoration passed');

// A tight viewport full of long names must not try to measure every record
// when there is no room left. Spatial badges still account for every record.
let measured = 0;
const packed = Array.from({ length: 15000 }, (_, id) => ({
  id: String(id),
  x: (id % 100) / 100,
  y: (id % 150) / 150,
  linked: true,
  note: id % 2 === 0,
}));
const packedView = place(
  {
    width: 320,
    height: 330,
    points: packed,
    selected: '0',
    measure() {
      measured++;
      return { w: 135, h: 52 };
    },
  },
  home,
);
assert.ok(measured <= 12);
assert.equal(
  packedView.shown.reduce((n, p) => n + 1 + p.grouped, 0),
  packed.length,
);
for (const p of tree.positions.values()) assert.ok(Math.max(Math.abs(p.x), Math.abs(p.y)) <= 1);
