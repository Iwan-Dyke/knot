/* The offline worker and its fallback run the same fixed-step simulation.
   Only numeric geometry, endpoints and motion settings enter it. */
/**
 * @param {Float32Array} world
 * @param {Uint32Array} links
 * @param {Partial<SimulationGeometry>} geometry
 * @returns {(percent:number,pin?:DragPin | null)=>boolean}
 */
function createLibraryForces(world, links, { seeds = world, aspect = 1, openingStep = 0 } = {}) {
  const count = world.length / 2;
  // Work in a constant-area rectangle shaped like the stage. Preserve some
  // horizontal space for names, particularly in small neighbourhoods.
  const stretch = Math.max(0.5, Math.min(3, aspect));
  const sx = stretch ** (0.4 * Math.min(1, count / 80)),
    sy = 1 / sx;
  const positions = world.map((value, i) => value * (i % 2 ? sy : sx));
  const plan =
    typeof planLibraryClusters === 'function'
      ? planLibraryClusters
      : require('./library_clusters.js');
  const guides = plan(seeds, links, sx, sy);
  const firstGroup = guides.find(Boolean);
  const interleaved = count >= 25 && guides.some((group) => group && group !== firstGroup);
  const settleSteps = 240,
    quietSteps = 10;
  const velocity = new Float32Array(positions.length);
  const force = new Float32Array(positions.length);
  const degree = new Uint32Array(count);
  const lengths = new Float32Array(links.length / 2);
  // Work out the strength of each bridge once, outside the frame loop.
  const stiffness = new Float64Array(links.length / 2);
  // Large networks have many long cross-links. Give local separation more
  // influence there so the whole graph doesn't compress around its hubs.
  const spring = Math.max(0.018, Math.min(0.043, 0.7 / Math.sqrt(count)));
  for (const i of links) degree[i]++;
  // A high-degree hub needs room for its spokes. Average the spring forces
  // at each endpoint so that hundreds of links cannot launch it off screen.
  for (let i = 0; i < links.length; i += 2) {
    const degreeMax = Math.max(degree[links[i]], degree[links[i + 1]]);
    const group = guides[links[i]];
    const local = group === guides[links[i + 1]];
    stiffness[i / 2] = local ? spring : spring * 0.22;
    const compact = group && local && group.size < count * 0.75;
    const scale = compact ? 0.78 : 1;
    lengths[i / 2] = scale * (1.18 + Math.min(1.2, Math.log2(degreeMax) * 0.15));
  }

  const next = new Int32Array(count);
  const keys = new Int32Array(count);

  /** @type {Int32Array} */
  let head;
  /** @type {Float32Array | null} */
  let rest;
  /** @type {Float32Array | null} */
  let bias;
  /** @type {number} */
  let spacing;
  let side = 0,
    gap = 0,
    spread = 1,
    opening = interleaved && openingStep >= 0,
    age = Math.max(0, openingStep),
    quiet = 0;
  function separate() {
    // Each point only repels neighbours within one cell. Bound each bucket
    // walk even if many records start at exactly the same coordinates.
    head.fill(-1);
    const contact = gap * spread;
    /** @param {number} v */
    const cell = (v) => Math.min(side - 2, Math.max(1, Math.floor(v / contact + side / 2)));
    for (let i = 0; i < count; i++) {
      const key = cell(positions[2 * i]) + side * cell(positions[2 * i + 1]);
      keys[i] = key;
      next[i] = head[key];
      head[key] = i;
    }
    // Visit each pair once. Check earlier points in this bucket, the bucket
    // to its right, and the three buckets in the row below.
    const offsets = [0, 1, side - 1, side, side + 1];
    for (let i = 0; i < count; i++) {
      const a = 2 * i,
        x = positions[a],
        y = positions[a + 1];
      const key = keys[i];
      for (let k = 0; k < offsets.length; k++) {
        let checked = 0;
        const first = k === 0 ? next[i] : head[key + offsets[k]];
        for (let j = first; j !== -1 && checked++ < 24; j = next[j]) {
          const b = 2 * j;
          let dx = x - positions[b],
            dy = y - positions[b + 1];
          const squared = dx * dx + dy * dy;
          if (squared >= contact * contact) continue;
          if (squared === 0) {
            const angle = (i + j) * 2.399963;
            dx = Math.cos(angle) * gap * 0.001;
            dy = Math.sin(angle) * gap * 0.001;
          }
          const push = 0.28 * (contact / Math.sqrt(dx * dx + dy * dy) - 1);
          force[a] += dx * push;
          force[a + 1] += dy * push;
          force[b] -= dx * push;
          force[b + 1] -= dy * push;
        }
      }
    }
  }
  function attract() {
    const limit = gap * (1.5 + 3 * (1 - spread));
    for (let i = 0; i < links.length; i += 2) {
      const from = links[i],
        to = links[i + 1];
      const a = 2 * from,
        b = 2 * to;
      const dx = positions[b] - positions[a],
        dy = positions[b + 1] - positions[a + 1];
      const d = Math.sqrt(dx * dx + dy * dy);
      if (!d) continue;
      // Limit the influence of far-away cross-links on local structure.
      const strength = stiffness[i / 2];
      const pull = (strength * Math.min(limit, d - gap * spread * lengths[i / 2])) / d;
      const fx = dx * pull,
        fy = dy * pull;
      force[a] += fx / degree[from];
      force[a + 1] += fy / degree[from];
      force[b] -= fx / degree[to];
      force[b + 1] -= fy / degree[to];
    }
  }

  function guideClusters() {
    const scale = spacing / 100;
    for (let i = 0; i < count; i++) {
      const group = guides[i];
      if (!group || (count < 25 && group.size > count * 0.75)) continue;
      const a = 2 * i;
      const dx = group.x * scale - positions[a],
        dy = group.y * scale - positions[a + 1];
      const x = dx / Math.max(group.rx * scale, gap / 2);
      const y = dy / Math.max(group.ry * scale, gap / 2);
      const radius = Math.sqrt(x * x + y * y);
      // Outside the inner ellipse pull the group together. Inside it,
      // leave local spacing to contacts and springs with only a weak bias.
      const pull = radius > 0.7 ? 0.04 * (1 - 0.7 / radius) : 0;
      const bias = Math.min(
        0.003,
        (0.006 * gap) / (Math.max(group.rx, group.ry) * scale) + 0.00012,
      );
      force[a] += dx * pull + x * bias;
      force[a + 1] += dy * pull + y * bias;
    }
  }

  function accumulate() {
    force.fill(0);
    guideClusters();
    separate();
    attract();
  }

  /** @param {number} percent */
  function resize(percent) {
    rest = bias = null;
    if (spacing !== undefined) {
      opening = false;
      age = quiet = 0;
    }
    spacing = percent;
    gap = (Math.min(0.72, 1.53 / Math.sqrt(count)) * spacing) / 100;
    side = Math.ceil((4 * Math.max(sx, sy) * spacing) / (100 * gap)) + 4;
    head = new Int32Array(side * side);
  }

  /**
   * @param {DragPin} pin
   * @param {number} held
   * @param {boolean} cold
   */
  function applyPin(pin, held, cold) {
    if (cold) {
      // After cooling, only changes in spring tension or contact should
      // propagate. Cancel the residual force at the settled pose so that
      // pulling one group doesn't restart unrelated parts of the graph.
      rest = positions.slice();
      velocity.fill(0);

      accumulate();
      bias = force.slice();
    }
    age = quiet = 0;
    positions[held] = pin.x * sx;
    positions[held + 1] = pin.y * sy;
    velocity[held] = velocity[held + 1] = 0;
  }

  /** @param {number} held */
  function integrate(held) {
    // Damping removes oscillation. Cool the tail of a long adjustment so
    // even a frustrated cluster eventually settles and stops requesting work.
    const heat = Math.max(0, 1 - (age / settleSteps) ** 2);
    // Big layouts must still be able to cross the stage before cooling.
    const limit = Math.min(0.04, Math.max(0.017, gap * 0.135));
    let fastest = 0;
    for (let i = 0; i < positions.length; i++) {
      if (i === held || i === held + 1) continue;
      const p = positions[i];
      const edge = ((i % 2 ? sy : sx) * spacing) / 100;
      const boundary = Math.max(0, Math.abs(p) - edge) * Math.sign(p);
      const restoring = rest ? bias[i] + 0.006 * (p - rest[i]) : 0.095 * boundary;
      const v = 0.76 * velocity[i] + heat * (force[i] - restoring);
      velocity[i] = Math.max(-limit, Math.min(limit, v));
      positions[i] += velocity[i];
      fastest = Math.max(fastest, Math.abs(velocity[i]));
    }
    quiet = spread === 1 && fastest < gap * 0.001 ? quiet + 1 : 0;
    return ++age < settleSteps && quiet < quietSteps;
  }

  return function step(percent, pin) {
    const cold = !spacing || quiet >= quietSteps || age >= settleSteps;
    if (spacing !== percent) resize(percent);
    const held = pin ? 2 * pin.index : -2;
    // Let interleaved groups pass through each other in the first second,
    // then open up the space between individual records.
    if (pin) opening = false;
    spread = opening ? Math.min(1, 0.56 + age / 150) : 1;
    if (pin) applyPin(pin, held, cold);
    accumulate();
    const moving = integrate(held);
    for (let i = 0; i < world.length; i += 2) {
      world[i] = positions[i] / sx;
      world[i + 1] = positions[i + 1] / sy;
    }
    return moving;
  };
}
if (typeof module !== 'undefined' && module.exports) module.exports = createLibraryForces;
