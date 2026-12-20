/* A deterministic display hierarchy. Every record has exactly one leaf location. */
const LibraryMapModel = (() => {
  function build(nodes, edges) {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const neighbours = new Map(nodes.map((n) => [n.id, new Set()]));
    for (const e of edges) {
      neighbours.get(e.from).add(e.to);
      neighbours.get(e.to).add(e.from);
    }
    function rank(a, b) {
      return (
        neighbours.get(b).size - neighbours.get(a).size ||
        Number(byId.get(b).role === 'entity') - Number(byId.get(a).role === 'entity') ||
        byId.get(a).title.localeCompare(byId.get(b).title) ||
        a.localeCompare(b)
      );
    }
    const regions = new Map(),
      leaf = new Map();
    function partition(ids, key, parent, title) {
      const region = { key, parent, title, ids, children: [] };
      regions.set(key, region);
      if (ids.length <= (parent === null ? 24 : 8)) {
        for (const id of ids) leaf.set(id, key);
        return region;
      }
      const isolated = parent === null ? ids.filter((id) => !neighbours.get(id).size) : [];
      const remaining = new Set(ids);
      for (const id of isolated) remaining.delete(id);
      // Grow each bounded region along actual links. Disconnected fragments use
      // the next landmark in stable rank order when a frontier is exhausted.
      const capacity = Math.max(8, Math.ceil(remaining.size / 6));
      let cursor = 0;
      while (remaining.size) {
        const batch = [];
        while (batch.length < capacity && remaining.size) {
          while (!remaining.has(ids[cursor])) cursor++;
          const queue = [ids[cursor]];
          remaining.delete(ids[cursor]);
          for (let i = 0; i < queue.length; i++) {
            const id = queue[i];
            batch.push(id);
            for (const other of [...neighbours.get(id)].sort(rank)) {
              if (batch.length + queue.length - i - 1 >= capacity) break;
              if (remaining.delete(other)) queue.push(other);
            }
          }
        }
        batch.sort(rank);
        region.children.push(
          partition(batch, key + '.' + region.children.length, key, byId.get(batch[0]).title),
        );
      }
      if (isolated.length)
        region.children.push(partition(isolated, key + '.isolated', key, 'Unconnected records'));
      return region;
    }
    const root = partition([...byId.keys()].sort(rank), 'all', null, 'Whole map');
    const positions = new Map();
    function place(region, x, y, radius, links) {
      Object.assign(region, { x, y, radius });
      const children = region.children;
      const members = children.length ? children.map((c) => c.ids) : region.ids.map((id) => [id]);
      const owner = new Map();
      members.forEach((ids, i) => ids.forEach((id) => owner.set(id, i)));
      const weights = members.map(() => Array(members.length).fill(0));
      const internal = members.map(() => []);
      for (const edge of links) {
        const a = owner.get(edge.from),
          b = owner.get(edge.to);
        if (a === b) internal[a].push(edge);
        else {
          weights[a][b]++;
          weights[b][a]++;
        }
      }
      const points = arrange(weights, region.key);
      points.forEach((point, i) => {
        const px = x + point.x * radius,
          py = y + point.y * radius;
        if (children.length) {
          const nearest = Math.min(
            1,
            ...points
              .filter((p) => p !== point)
              .map((p) => Math.hypot(p.x - point.x, p.y - point.y)),
          );
          place(children[i], px, py, radius * nearest * 0.44, internal[i]);
        } else positions.set(region.ids[i], { x: px, y: py });
      });
    }
    place(root, 0, 0, 1, edges);
    // Nested regions can extend beyond the outer ring. Fit every leaf at
    // overview scale while retaining the same centres for region links.
    let extent = 1;
    for (const p of positions.values()) extent = Math.max(extent, Math.abs(p.x), Math.abs(p.y));
    if (extent > 1) {
      for (const p of positions.values()) {
        p.x /= extent;
        p.y /= extent;
      }
      for (const region of regions.values()) {
        if (region === root) continue;
        region.x /= extent;
        region.y /= extent;
        region.radius /= extent;
      }
    }
    return { regions, leaf, byId, positions };
  }

  // Lay out the small graph or one group of siblings. The first is the parent's landmark: fixing
  // it at the origin gives the same record one position at every zoom level.
  function arrange(weights, key) {
    const turn = [...key].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 0) * 0.01;
    const points = weights.map((_, i) => ({
      x: i ? Math.cos(turn + i * 2.4) * Math.sqrt(i / weights.length) : 0,
      y: i ? Math.sin(turn + i * 2.4) * Math.sqrt(i / weights.length) : 0,
    }));
    const max = Math.log1p(Math.max(1, ...weights.flat()));
    for (let step = 0; step < 72; step++) {
      const forces = points.map(() => ({ x: 0, y: 0 }));
      for (let i = 0; i < points.length; i++) {
        for (let j = i + 1; j < points.length; j++) {
          const dx = points[j].x - points[i].x,
            dy = points[j].y - points[i].y;
          const distance = Math.max(0.001, Math.hypot(dx, dy));
          const strength = Math.log1p(weights[i][j]) / max;
          const pull = ((distance - (1.45 - 0.88 * strength)) * (0.1 + strength)) / distance;
          forces[i].x += dx * pull;
          forces[i].y += dy * pull;
          forces[j].x -= dx * pull;
          forces[j].y -= dy * pull;
        }
      }
      for (let i = 1; i < points.length; i++) {
        points[i].x += forces[i].x * 0.12;
        points[i].y += forces[i].y * 0.12;
      }
    }
    const extent = Math.max(1, ...points.map((p) => Math.hypot(p.x, p.y)));
    return points.map((p) => ({ x: p.x / extent, y: p.y / extent }));
  }

  function project(tree, key, nodes, edges) {
    const region = tree.regions.get(key);
    if (!region) return null;
    const allowed = new Set(nodes.map((n) => n.id)),
      owner = new Map();
    const groups = [];
    function add(key, title, ids, record) {
      const members = ids.filter((id) => allowed.has(id));
      if (!members.length) return;
      groups.push({ key, title, count: members.length, record });
      for (const id of members) owner.set(id, key);
    }
    if (region.children.length) {
      for (const child of region.children) add(child.key, child.title, child.ids, null);
    } else {
      for (const id of region.ids) add(id, tree.byId.get(id).title, [id], id);
    }
    const pairs = new Map(),
      connected = new Set();
    let inside = 0,
      crossing = 0;
    for (const e of edges) {
      const a = owner.get(e.from),
        b = owner.get(e.to);
      if (!a && !b) continue;
      if (a && b) inside++;
      else crossing++;
      connected.add(e.from);
      connected.add(e.to);
      // An overview line is an undirected count. Its members retain direction,
      // parallel assertions, self-links, qualifications and exact identity.
      const ends = [a || '', b || ''].sort();
      const pair = JSON.stringify(ends);
      if (!pairs.has(pair)) pairs.set(pair, { ends, edges: [] });
      pairs.get(pair).edges.push(e);
    }
    const bundles = [...pairs.values()].sort((a, b) => b.edges.length - a.edges.length);
    return {
      region,
      groups,
      bundles,
      inside,
      crossing,
      total: owner.size,
      isolated: [...owner.keys()].filter((id) => !connected.has(id)).length,
    };
  }
  return { build, project };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapModel;
