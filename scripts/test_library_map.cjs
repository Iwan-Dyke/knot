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
