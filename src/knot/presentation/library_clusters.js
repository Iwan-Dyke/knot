/* The label and physics workers share this partition of the eligible graph.
   Temporary groups never become records or relationships. */
/** @param {number} count @param {Uint32Array} links */
function groupLibraryRecords(count, links) {
  // One vote per distinct neighbour, even with reciprocal or parallel edges.
  // Every original edge still contributes a spring in the force calculation.
  /** @type {Set<number>[]} */
  const neighbours = Array.from({ length: count }, () => new Set());
  for (let i = 0; i < links.length; i += 2) {
    const a = links[i],
      b = links[i + 1];
    if (a === b) continue;
    neighbours[a].add(b);
    neighbours[b].add(a);
  }

  function propagate() {
    // Start with the busiest local hub. Stable indices break ties.
    const labels = new Uint32Array(count);
    for (let i = 0; i < count; i++) {
      let hub = i;
      for (const j of neighbours[i]) {
        const difference = neighbours[j].size - neighbours[hub].size;
        if (difference > 0 || (difference === 0 && j < hub)) hub = j;
      }
      labels[i] = hub;
    }
    // Bound startup work even on a long chain. Alternate direction and
    // retain the current label on a tie to avoid oscillating at a bridge.
    const votes = new Uint32Array(count);
    for (let pass = 0; pass < 6; pass++) {
      let changed = false;
      for (let k = 0; k < count; k++) {
        const i = pass % 2 ? k : count - 1 - k;
        let best = labels[i];
        for (const j of neighbours[i]) votes[labels[j]]++;
        for (const j of neighbours[i]) if (votes[labels[j]] > votes[best]) best = labels[j];
        for (const j of neighbours[i]) votes[labels[j]] = 0;
        if (best !== labels[i]) {
          labels[i] = best;
          changed = true;
        }
      }
      if (!changed) break;
    }
    return labels;
  }

  /** @param {Uint32Array} labels */
  function groupByConnectivity(labels) {
    const size = new Uint32Array(count),
      volume = new Uint32Array(count);
    const external = new Uint32Array(count),
      peak = new Uint32Array(count);
    for (let i = 0; i < count; i++) {
      const id = labels[i];
      size[id]++;
      volume[id] += neighbours[i].size;
      peak[id] = Math.max(peak[id], neighbours[i].size);
      for (const j of neighbours[i]) if (labels[j] !== id) external[id]++;
    }

    // Keep a connected component together unless it has well-supported
    // cores. Leave singletons free to move out of the way of linked records.
    const groups = new Int32Array(count).fill(-1);
    const seen = new Uint8Array(count);
    for (let start = 0; start < count; start++) {
      if (seen[start] || !neighbours[start].size) continue;
      const component = [start];
      seen[start] = 1;
      for (const i of component) {
        for (const j of neighbours[i]) {
          if (seen[j]) continue;
          seen[j] = 1;
          component.push(j);
        }
      }

      // Require a hub, at least three quarters of incident links internal
      // and either a cycle or enough members to stand out in this component.
      const minimum = Math.sqrt(component.length);
      const queue = component.filter((i) => {
        const id = labels[i];
        const internal = (volume[id] - external[id]) / 2;
        return (
          size[id] >= 4 &&
          peak[id] >= 4 &&
          external[id] * 4 <= volume[id] &&
          (internal >= size[id] || size[id] >= minimum)
        );
      });
      if (!queue.length) {
        for (const i of component) groups[i] = start;
        continue;
      }

      // Simultaneous breadth-first expansion attaches fringe records to a
      // nearest core, including short chains between two groups.
      for (const i of queue) groups[i] = labels[i];
      for (const i of queue) {
        for (const j of neighbours[i]) {
          if (groups[j] !== -1) continue;
          groups[j] = groups[i];
          queue.push(j);
        }
      }
    }
    return groups;
  }

  return { neighbours, groups: groupByConnectivity(propagate()) };
}

/** Geometry for Live network only.
 * @param {Float32Array} positions
 * @param {Uint32Array} links
 * @param {number} halfWidth
 * @param {number} halfHeight
 */
function planLibraryClusters(positions, links, halfWidth, halfHeight) {
  const count = positions.length / 2;
  /** @typedef {Point & {size:number, rx:number, ry:number, adjacent:Cluster[]}} Cluster */
  function collect() {
    const { neighbours, groups } = groupLibraryRecords(count, links);
    /** @type {Map<number, Cluster>} */
    const clusters = new Map();
    /** @type {(Cluster|undefined)[]} */
    const guides = new Array(count);
    for (let i = 0; i < count; i++) {
      const id = groups[i];
      if (id === -1) continue;
      if (!clusters.has(id)) clusters.set(id, { x: 0, y: 0, size: 0, rx: 0, ry: 0, adjacent: [] });
      const group = clusters.get(id);
      guides[i] = group;
      group.x += positions[2 * i];
      group.y += positions[2 * i + 1];
      group.size++;
    }
    for (const g of clusters.values()) {
      g.x /= g.size;
      g.y /= g.size;
    }
    for (let i = 0; i < count; i++) {
      for (const j of neighbours[i]) {
        if (guides[i] !== guides[j]) guides[i].adjacent.push(guides[j]);
      }
    }
    return { guides, clusters: [...clusters.values()] };
  }

  /** @param {Cluster[]} groups */
  function orderNeighbours(groups) {
    // Smooth only the starting centres used to order the regions. Linked
    // groups tend to stay nearby even when their map seeds are far apart.
    const linked = groups.filter((g) => g.adjacent.length);
    for (let pass = 0; pass < 6; pass++) {
      const centres = linked.map((g) => {
        let x = 0,
          y = 0;
        for (const other of g.adjacent) {
          x += other.x;
          y += other.y;
        }
        return { x: (g.x + x / g.adjacent.length) / 2, y: (g.y + y / g.adjacent.length) / 2 };
      });
      linked.forEach((g, i) => Object.assign(g, centres[i]));
    }
  }

  /** @param {Cluster[]} groups */
  function split(groups) {
    const total = groups.reduce((sum, g) => sum + g.size, 0);
    // A dominant group needs its own side of the cut. Otherwise the
    // remaining groups get squeezed into a strip alongside it.
    const dominant = groups.findIndex((g) => g.size > (total * 2) / 3);
    if (dominant >= 0) {
      const [group] = groups.splice(dominant, 1);
      if (dominant < groups.length / 2) groups.unshift(group);
      else groups.push(group);
    }
    let sum = 0,
      index = 0,
      share = 0;
    for (let i = 0; i < groups.length - 1; i++) {
      sum += groups[i].size;
      if (Math.abs(0.5 - sum / total) < Math.abs(0.5 - share)) {
        index = i + 1;
        share = sum / total;
      }
    }
    return { first: groups.slice(0, index), second: groups.slice(index), share };
  }

  /** @type {{groups:Cluster[], x:number, y:number}[]} */
  const regions = [];
  /**
   * Divide the long axis in proportion to population. The resulting
   * ellipses are soft guides for physics, never hard bounds on a record.
   * @param {Cluster[]} groups
   * @param {number} x
   * @param {number} y
   * @param {number} rx
   * @param {number} ry
   */
  function pack(groups, x, y, rx, ry) {
    if (groups.length === 1) {
      Object.assign(groups[0], { x, y, rx, ry });
      return;
    }
    regions.push({ groups, x, y });
    const horizontal = rx >= ry;
    groups.sort((a, b) => (horizontal ? a.x - b.x : a.y - b.y));
    const { first, second, share } = split(groups);
    if (horizontal) {
      pack(first, x - rx * (1 - share), y, rx * share, ry);
      pack(second, x + rx * share, y, rx * (1 - share), ry);
    } else {
      pack(first, x, y - ry * (1 - share), rx, ry * share);
      pack(second, x, y + ry * share, rx, ry * (1 - share));
    }
  }

  function shortenBridges() {
    // Reflect an entire region only if this shortens the sum of squared
    // bridge lengths. Internal distances and allocated areas stay intact.
    for (const { groups, x, y } of regions.reverse()) {
      const members = new Set(groups);
      let dx = 0,
        dy = 0;
      for (const g of groups) {
        for (const other of g.adjacent) {
          if (members.has(other)) continue;
          dx += (g.x - x) * (other.x - x);
          dy += (g.y - y) * (other.y - y);
        }
      }
      for (const g of groups) {
        if (dx < 0) g.x = 2 * x - g.x;
        if (dy < 0) g.y = 2 * y - g.y;
      }
    }
  }

  const { guides, clusters } = collect();
  if (clusters.length) {
    orderNeighbours(clusters);
    pack(clusters, 0, 0, halfWidth, halfHeight);
    shortenBridges();
    // The solver only needs the resulting geometry while it runs.
    for (const group of clusters) group.adjacent.length = 0;
  }
  return guides;
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = planLibraryClusters;
  module.exports.groupLibraryRecords = groupLibraryRecords;
}
