/* A deterministic display hierarchy. Every record has exactly one leaf location. */
function createLibraryMapModel() {
  // This factory is serialized into a worker. Keep every dependency inside it.
  /** @param {LayoutNode[]} nodes @param {LayoutLink[]} edges */
  function hierarchy(nodes, edges) {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    /** @type {Map<string,Set<string>>} */
    const neighbours = new Map(nodes.map((n) => [n.id, new Set()]));
    for (const e of edges) {
      neighbours.get(e.from).add(e.to);
      neighbours.get(e.to).add(e.from);
    }
    /** @param {string} a @param {string} b */
    function rank(a, b) {
      return (
        neighbours.get(b).size - neighbours.get(a).size ||
        Number(byId.get(b).role === 'entity') - Number(byId.get(a).role === 'entity') ||
        byId.get(a).title.localeCompare(byId.get(b).title) ||
        a.localeCompare(b)
      );
    }

    /** @type {Map<string,MapRegion>} */
    const regions = new Map();
    /** @type {Map<string,string>} */
    const leaf = new Map();
    /**
     * @param {string[]} ids
     * @param {string} key
     * @param {string | null} parent
     * @param {string} title
     * @returns {MapRegion}
     */
    function partition(ids, key, parent, title) {
      /** @type {MapRegion} */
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

    return { root, regions, leaf, byId };
  }

  /** @param {MapRegion} root @param {LayoutLink[]} edges */
  function placeRegions(root, edges) {
    /** @type {Map<string,Point>} */
    const positions = new Map();
    /**
     * @param {MapRegion} region
     * @param {number} x
     * @param {number} y
     * @param {number} radius
     * @param {LayoutLink[]} links
     */
    function place(region, x, y, radius, links) {
      Object.assign(region, { x, y, radius });
      const children = region.children;
      const members = children.length ? children.map((c) => c.ids) : region.ids.map((id) => [id]);
      /** @type {Map<string,number>} */
      const owner = new Map();
      members.forEach((ids, i) => ids.forEach((id) => owner.set(id, i)));
      /** @type {number[][]} */
      const weights = members.map(() => Array(members.length).fill(0));
      /** @type {LayoutLink[][]} */
      const internal = members.map(() => /** @type {LayoutLink[]} */ ([]));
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
    return positions;
  }

  /**
   * @param {MapRegion} root
   * @param {Map<string,MapRegion>} regions
   * @param {Map<string,Point>} positions
   * @param {number} count
   */
  function fitRegions(root, regions, positions, count) {
    if (root.children.length) {
      spread(root.ids.map((id) => positions.get(id)));
      for (const region of regions.values()) {
        if (region === root) continue;
        const landmark = positions.get(region.ids[0]);
        region.x = landmark.x;
        region.y = landmark.y;
        let radius = 0;
        for (const id of region.ids) {
          const point = positions.get(id);
          radius = Math.max(radius, Math.abs(point.x - landmark.x), Math.abs(point.y - landmark.y));
        }
        region.radius = Math.min(
          regions.get(region.parent).radius * 0.95,
          Math.max(radius, 1 / Math.sqrt(count)),
        );
      }
    }
  }

  /**
   * @param {MapRegion} root
   * @param {Map<string,Point>} positions
   * @param {number} count
   */
  function spatialGrids(root, positions, count) {
    // Rank order is fixed in world space. At any zoom a cell can yield a
    // representative name without measuring or sorting all its occupants.
    /** @type {SpatialGrid[]} */
    const grids = [];
    for (let side = 8; side <= 256 && side * side <= count * 8; side *= 2) {
      /** @type {Map<number,number[]>} */
      const cells = new Map();
      /** @param {number} value */
      const cell = (value) => Math.min(side - 1, Math.floor(((value + 1) * side) / 2));
      root.ids.forEach((id, rank) => {
        const p = positions.get(id);
        const key = cell(p.y) * side + cell(p.x);
        if (!cells.has(key)) cells.set(key, []);
        cells.get(key).push(rank);
      });
      grids.push({ side, cells });
    }
    return grids;
  }

  /** @param {LayoutNode[]} nodes @param {LayoutLink[]} edges */
  function build(nodes, edges) {
    const { root, regions, leaf, byId } = hierarchy(nodes, edges);
    const positions = placeRegions(root, edges);
    fitRegions(root, regions, positions, nodes.length);
    const grids = spatialGrids(root, positions, nodes.length);
    return { regions, leaf, byId, positions, grids };
  }

  // Nested groups shrink faster than the number of records they contain.
  // Spread each axis by rank, preserving local order, then separate close
  // neighbours with a short, bounded grid pass. Never run physics on zoom.
  /** @param {Point[]} points */
  function spread(points) {
    const gap = 1.32 / Math.sqrt(points.length);
    const side = Math.ceil(2 / gap) + 2;
    for (const axis of /** @type {const} */ (['x', 'y'])) {
      const ordered = [...points].sort((a, b) => a[axis] - b[axis]);
      ordered.forEach((p, i) => {
        p[axis] = 0.24 * p[axis] + 0.76 * ((2 * i + 1) / points.length - 1);
      });
    }
    for (const p of points) {
      const { x, y } = p;
      p.x = x * Math.sqrt(1 - (y * y) / 2);
      p.y = y * Math.sqrt(1 - (x * x) / 2);
    }
    points[0].x = points[0].y = 0;
    for (let pass = 0; pass < 14; pass++) {
      /** @type {Map<number,Point[]>} */
      const cells = new Map();
      for (const p of points) {
        const key = Math.floor((p.x + 1) / gap) + side * Math.floor((p.y + 1) / gap);
        for (let j = -1; j <= 1; j++)
          for (let i = -1; i <= 1; i++) {
            const bucket = cells.get(key + side * j + i);
            if (!bucket) continue;
            for (const q of bucket) {
              const dx = p.x - q.x,
                dy = p.y - q.y;
              const d2 = dx * dx + dy * dy;
              if (d2 >= gap * gap || d2 === 0) continue;
              const k = (gap / Math.sqrt(d2) - 1) * 0.5;
              p.x += dx * k;
              p.y += dy * k;
              if (q !== points[0]) {
                q.x -= dx * k;
                q.y -= dy * k;
              }
            }
          }
        if (!cells.has(key)) cells.set(key, []);
        cells.get(key).push(p);
      }
    }
    let extent = 1;
    for (const p of points) extent = Math.max(extent, Math.abs(p.x), Math.abs(p.y));
    for (const p of points) {
      p.x /= extent;
      p.y /= extent;
    }
  }

  // Lay out the small graph or one group of siblings. The first is the parent's landmark: fixing
  // it at the origin gives the same record one position at every zoom level.
  /** @param {number[][]} weights @param {string} key */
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
    return points.map((p) => {
      const scale =
        key === 'all' && points.length > 8 ? 1 + 0.6 * (1 - Math.hypot(p.x, p.y) / extent) : 1;
      return { x: (p.x * scale) / extent, y: (p.y * scale) / extent };
    });
  }

  /**
   * @param {Pick<MapTree,'regions'> & {byId:Map<string,LayoutNode>}} tree
   * @param {string} key
   * @param {LayoutNode[]} nodes
   * @param {LibraryEdge[]} edges
   */
  function project(tree, key, nodes, edges) {
    const region = tree.regions.get(key);
    if (!region) return null;

    const allowed = new Set(nodes.map((n) => n.id));
    /** @type {Map<string,string>} */
    const owner = new Map();
    /** @type {{key:string;title:string;count:number; record:string | null}[]} */
    const groups = [];
    /**
     * @param {string} key
     * @param {string} title
     * @param {string[]} ids
     * @param {string | null} record
     */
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

    /** @type {Map<string,{ends:string[];edges:LibraryEdge[]}>} */
    const pairs = new Map();
    const connected = new Set();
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
  // A dense overview represents every connection once in a world-space
  // raster. Count overlapping strokes with a soft ceiling so hubs do not
  // turn into opaque wedges. Individual edges are drawn live above this.
  /** @param {Map<string,Point>} positions @param {LayoutLink[]} edges */
  function density(positions, edges) {
    if (edges.length <= 1400) return null;
    const width = 1024,
      height = 640;
    const pixels = new Uint8ClampedArray(width * height);
    /** @param {Point} p */
    const pixel = (p) => ({ x: (1 + p.x) * (width - 1) * 0.5, y: (1 + p.y) * (height - 1) * 0.5 });
    for (const e of edges) {
      const a = pixel(positions.get(e.from)),
        b = pixel(positions.get(e.to));
      const steps = Math.max(1, Math.ceil(Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y))));
      const dx = (b.x - a.x) / steps,
        dy = (b.y - a.y) / steps;
      for (let i = 0; i <= steps; i++) {
        if (e.navigation && i % 10 >= 5) continue;
        const k = Math.round(a.x + dx * i) + width * Math.round(a.y + dy * i);
        if (pixels[k] < 255) pixels[k]++;
      }
    }
    return { width, height, pixels };
  }
  return { build, project, density };
}
const LibraryMapModel = createLibraryMapModel();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapModel;
