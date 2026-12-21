const { test } = require('node:test');
const assert = require('node:assert/strict');
const { build, project, density } = require('../src/knot/presentation/library_map_model.js');
const { qualifiers } = require('../src/knot/presentation/library_map_labels.js');
const { trace, frame: fitSelection } = require('../src/knot/presentation/library_map_focus.js');
const {
  connectionDistance,
  view,
  place,
  intersects,
  levelFor,
} = require('../src/knot/presentation/library_map_layout.js');
/** @type {LayoutNode[]} */
const nodes = Array.from({ length: 121 }, (_, i) => ({
  id: 'n' + i,
  title: 'Record ' + i,
  role: 'entity',
}));
/** @param {string} id @param {string} from @param {string} to @returns {LibraryEdge} */
function edge(id, from, to) {
  return { id, from, to, label: 'connects', navigation: false, kind: 'Observation', themeIds: [] };
}
const edges = nodes.slice(1, -2).map((n, i) => edge('e' + i, 'n0', n.id));
edges.push(edge('reverse', 'n1', 'n0'), edge('loop', 'n1', 'n1'));
const tree = build(nodes, edges);
const home = { x: 0, y: 0, radius: 1 };

test('Namesakes use their kind, then an alias, then a distinct part of their saved ID', () => {
  /** @type {MapRecordName} */
  const entity = { id: 'field', title: 'Field study', role: 'entity', entityTypes: ['Project'] };
  const aliases = ['Field study', 'Shared alias'];
  /** @type {MapRecordName[]} */
  const records = [
    { ...entity, id: 'single', title: 'Garden' },
    { ...entity, id: 'note', title: 'Field  study', role: 'note', kind: 'Idea' },
    { ...entity, id: 'east', title: 'FIELD STUDY', aliases: ['Field study', 'East plot'] },
    { ...entity, id: 'urn:example:a999999', aliases },
    { ...entity, id: 'urn:example:b999999', aliases },
    { ...entity, id: 'action', entityTypes: ['Action'] },
  ];
  const labels = qualifiers(new Map(records.map((record) => [record.id, record])));
  assert.equal(labels.has('single'), false);
  assert.equal(labels.get('note'), 'Note · Idea');
  assert.equal(labels.get('action'), 'Action');
  assert.equal(labels.get('east'), 'Project · East plot');
  assert.match(labels.get('urn:example:a999999'), /a999999$/);
  assert.match(labels.get('urn:example:b999999'), /b999999$/);
  assert.deepEqual(
    labels,
    qualifiers(new Map(records.reverse().map((record) => [record.id, record]))),
  );
});

test('An arrow meets its mark on the exposed side and clears the name on the other side', () => {
  const point = { id: 'one', x: 125, y: 120 };
  /** @type {MapLabel} */
  const below = {
    ...point,
    anchor: 0,
    left: 35,
    top: 128,
    box: { left: 35, right: 215, top: 109, bottom: 154 },
  };
  assert.equal(connectionDistance(below, 1, 0), 14);
  assert.equal(connectionDistance(below, 0, -1), 14);
  assert.ok(point.y + connectionDistance(below, 0, 1) > below.box.bottom);
  /** @type {MapLabel} */
  const beside = {
    ...point,
    anchor: 6,
    left: 133,
    top: 107,
    box: { left: 114, right: 238, top: 107, bottom: 133 },
  };
  assert.equal(connectionDistance(beside, -1, 0), 14);
  assert.ok(point.x + connectionDistance(beside, 1, 0) > beside.box.right);
});
/** @param {ReturnType<typeof build>} tree @returns {MapPoints} */
function marks(tree) {
  return new Map(
    tree.regions
      .get('all')
      .ids.map((id, rank) => [
        id,
        { ...tree.positions.get(id), id, rank, index: rank, weight: 1, note: rank % 2 === 1 },
      ]),
  );
}
test('Map focus counts eligible records once and keeps each direction and claim', () => {
  const points = marks(tree);
  const outgoing = edge('out', 'n0', 'n1');
  const parallel = edge('parallel', 'n0', 'n1');
  const incoming = edge('in', 'n2', 'n0');
  const peer = edge('peer', 'n1', 'n2');
  const next = { ...edge('next', 'n3', 'n1'), navigation: true };
  const loop = edge('loop', 'n0', 'n0');
  const adjacent = new Map([
    ['n0', [outgoing, parallel, incoming, loop]],
    ['n1', [outgoing, parallel, peer, next]],
    ['n2', [incoming, peer]],
    ['n3', [next]],
  ]);
  const one = trace({ id: 'n0', extra: [], hops: null }, points, adjacent);
  assert.equal(one.only, false);
  assert.equal(one.reach, 2, 'Offer the next hop when a new record can appear');
  assert.deepEqual(
    [...one.depth],
    [
      ['n0', 0],
      ['n1', 1],
      ['n2', 1],
    ],
  );
  assert.ok([outgoing, parallel, incoming, loop].every(one.includes));
  assert.ok(!one.includes(peer) && !one.includes(next));
  const two = trace({ id: 'n0', extra: [], hops: 2 }, points, adjacent);
  assert.equal(two.only, true);
  assert.equal(two.reach, 2, 'Stop offering hops at the end of the component');
  assert.equal(two.depth.get('n3'), 2);
  assert.ok(two.includes(next));
  assert.equal(two.nearby.get('n3'), points.get('n3'), 'Use the moving point itself');

  const extra = ['n1', 'filtered', 'n1'];
  const only = trace({ id: 'n0', extra, hops: 0 }, points, adjacent);
  assert.deepEqual([...only.nearby.keys()], ['n0', 'n1']);
  assert.ok(only.includes(parallel) && !only.includes(incoming));
  const both = trace({ id: 'n0', extra, hops: 1 }, points, adjacent);
  assert.equal(both.depth.get('n3'), 1);
  assert.equal(both.depth.get('n1'), 0);
  assert.equal(both.nearby.size, 4);
  assert.ok(both.includes(peer));
  assert.equal(trace({ id: 'n0', extra: [], hops: 3 }, points, new Map()).nearby.size, 1);
});

test('Isolating a compact cluster frames its points and keeps a lone record at the current zoom', () => {
  const points = marks(tree);
  const first = points.get('n1');
  const group = new Map([['n1', first]]);
  const zoom = 0.42;
  assert.deepEqual(fitSelection(group, zoom, 0.02, 1.6), { x: first.x, y: first.y, radius: zoom });
  group.set('n2', { ...points.get('n2'), x: first.x + 0.15, y: first.y - 0.2 });
  const camera = fitSelection(group, zoom, 0.02, 1.6);
  assert.ok(camera.radius < zoom);
  const scene = view(360, 420, camera, tree, group);
  for (const point of group.values()) {
    const { x, y } = scene.project(point);
    assert.ok(x > 40 && x < 320 && y > 40 && y < 380);
  }
});

test('A dense selection can reach every neighbour beyond the name and branch limits', () => {
  const points = marks(tree);
  const adjacent = new Map([['n0', edges.filter((e) => [e.from, e.to].includes('n0'))]]);
  const scope = trace({ id: 'n0', extra: [], hops: 1 }, points, adjacent);
  assert.equal(scope.nearby.size, nodes.length - 2);
  assert.ok(!scope.nearby.has(nodes.at(-1).id));
});
test('Regional bundles preserve direction and every record, even after filtering', () => {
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
});

test('Map coordinates and membership are independent of input order', () => {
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
  assert.equal(
    new Set([...geography.values()].map((p) => [p.x, p.y].join(','))).size,
    nodes.length,
  );
});

test('Repeated links shorten the corresponding connection', () => {
  const triangle = nodes.slice(0, 3);
  /** @param {LayoutLink[]} links */
  const layout = (links) => build(triangle, links).positions;
  /** @param {Map<string,Point>} positions @param {string} a @param {string} b */
  const distance = (positions, a, b) =>
    Math.hypot(positions.get(a).x - positions.get(b).x, positions.get(a).y - positions.get(b).y);
  const pairs = [
    { navigation: false, from: 'n0', to: 'n1' },
    { navigation: false, from: 'n0', to: 'n2' },
    { navigation: false, from: 'n1', to: 'n2' },
  ];
  assert.ok(
    distance(layout([...pairs, ...Array(20).fill(pairs[0])]), 'n0', 'n1') <
      distance(layout(pairs), 'n0', 'n1'),
  );
});

test('A small reversal retains newly revealed names', () => {
  // Zoom is continuous. A band controls only how many names the viewport can
  // support. A small reversal must not remove newly revealed names.
  assert.equal(levelFor(1, 0), 0);
  assert.equal(levelFor(0.9, 0), 1);
  assert.equal(levelFor(0.94, 1), 1);
  assert.equal(levelFor(1, 1), 0);
});

test('Resizing reflows names just like opening at the new width', () => {
  const points = marks(tree);
  const desktop = view(1160, 500, home, tree, points);
  const narrow = view(340, 350, home, tree, points);
  /** @type {LabelOptions} */
  const options = {
    selected: 'n0',
    neighbours: new Map(),
    measure: (ids) => new Map(ids.map((id) => [id, { w: 150, h: 36 }])),
  };
  const original = place(desktop, options);
  const resized = place(narrow, options, original.saved);
  assert.deepEqual(resized, place(narrow, options));
  assert.deepEqual(place(desktop, options, resized.saved), original);
});

for (const [width, height] of [
  [1160, 500],
  [358, 366],
  [288, 312],
]) {
  test('Picking, zoom and label restoration at ' + width + ' × ' + height, () => {
    const points = marks(tree);
    const frame = view(width, height, home, tree, points);
    /** @type {LabelOptions} */
    const options = {
      selected: 'n0',
      neighbours: new Map(),
      measure: (ids) => new Map(ids.map((id) => [id, { w: Math.min(width * 0.4, 146), h: 36 }])),
    };
    const initial = place(frame, options);
    assert.equal(initial.shown[0].id, 'n0');
    assert.ok(initial.shown.length >= 3 && initial.shown.length < points.size);
    const next = view(width, height, { ...home, radius: 0.85 }, tree, points);
    const closer = place(next, options, initial.saved);
    assert.ok(closer.shown.some((p) => !initial.shown.some((q) => p.id === q.id)));
    assert.ok(closer.shown.length <= initial.shown.length + 2);
    const restored = place(next, options, structuredClone(closer.saved));
    assert.deepEqual(restored.shown, closer.shown);
    for (const scene of [initial, closer, restored]) {
      for (const [i, a] of scene.shown.entries()) {
        assert.ok(
          a.box.left >= 0 && a.box.right <= width && a.box.top >= 0 && a.box.bottom <= height,
        );
        for (const b of scene.shown.slice(i + 1)) assert.ok(!intersects(a.box, b.box));
        const projected = (scene === initial ? frame : next).project(points.get(a.id));
        assert.deepEqual({ x: a.x, y: a.y }, projected, 'Names never move a mark');
      }
    }
    for (const p of points.values()) {
      const { x, y } = frame.project(p);
      assert.equal(
        frame.nearest(x, y, 8).id,
        p.id,
        'Every mark is individually selectable at overview',
      );
    }
    const filtered = view(width, height, home, tree, new Map([['n0', points.get('n0')]]));
    const other = frame.project(points.get('n1'));
    assert.equal(filtered.nearest(other.x, other.y, 1), undefined);
  });
}
test('Fifteen thousand isolates fit without measuring every title', () => {
  // A tight viewport full of long names must not measure every record.
  // Include the all-isolated case, with no connections to drive placement.
  let measured = 0;
  /** @type {LayoutNode[]} */
  const packed = Array.from({ length: 15000 }, (_, i) => ({
    id: String(i),
    role: 'entity',
    title: 'Long synthetic name ' + i,
  }));
  const large = build(packed, []);
  const packedView = view(320, 330, home, large, marks(large));
  const visible = place(packedView, {
    selected: '0',
    neighbours: new Map(),
    measure(ids) {
      measured += ids.length;
      return new Map(ids.map((id) => [id, { w: 135, h: 52 }]));
    },
  });
  assert.ok(measured <= 12);
  assert.equal(visible.shown[0].id, '0');
  assert.equal(packedView.points.size, packed.length);
  assert.equal(
    new Set([...large.positions.values()].map((p) => p.x + ',' + p.y)).size,
    packed.length,
  );
  for (const p of large.positions.values()) assert.ok(Math.max(Math.abs(p.x), Math.abs(p.y)) <= 1);
  const overview = density(
    large.positions,
    packed.slice(1).map(({ id }) => ({ from: '0', to: id, navigation: false })),
  );
  assert.ok(overview.pixels.some((v) => v > 0));
  assert.equal(density(tree.positions, edges), null);
});
