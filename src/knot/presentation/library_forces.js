/* Fixed time steps in world coordinates. The same kernel runs in the offline
   worker and in the fallback. Only numeric positions and endpoints enter it. */
/**
 * @param {Float32Array} positions
 * @param {Uint32Array} links
 * @returns {(percent:number,pin?:DragPin | null)=>boolean}
 */
function createLibraryForces(positions, links) {
  const count = positions.length / 2;
  const settleSteps = 240,
    quietSteps = 10;
  const velocity = new Float32Array(positions.length);
  const force = new Float32Array(positions.length);
  const degree = new Uint32Array(count);
  const lengths = new Float32Array(links.length / 2);
  // Large networks have many long cross-links. Give local separation more
  // influence there so the whole graph doesn't compress around its hubs.
  const spring = Math.max(0.018, Math.min(0.043, 0.7 / Math.sqrt(count)));
  for (const i of links) degree[i]++;
  // A high-degree hub needs room for its spokes. Average the spring forces
  // at each endpoint so that hundreds of links cannot launch it off screen.
  for (let i = 0; i < links.length; i += 2)
    lengths[i / 2] =
      1.18 + Math.min(1.2, Math.log2(Math.max(degree[links[i]], degree[links[i + 1]])) * 0.15);

  const next = new Int32Array(count);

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
    age = 0,
    quiet = 0;
  function separate() {
    // Each point only repels neighbours within one cell. Bound each bucket
    // walk even if many records start at exactly the same coordinates.
    head.fill(-1);
    /** @param {number} v */
    const cell = (v) => Math.min(side - 2, Math.max(1, Math.floor(v / gap + side / 2)));
    for (let i = 0; i < count; i++) {
      const a = 2 * i,
        x = positions[a],
        y = positions[a + 1];
      const key = cell(x) + side * cell(y);
      for (let row = key - side; row <= key + side; row += side) {
        for (let k = row - 1; k <= row + 1; k++) {
          let checked = 0;
          for (let j = head[k]; j !== -1 && checked++ < 24; j = next[j]) {
            const b = 2 * j;
            let dx = x - positions[b],
              dy = y - positions[b + 1];
            const squared = dx * dx + dy * dy;
            if (squared >= gap * gap) continue;
            if (squared === 0) {
              const angle = (i + j) * 2.399963;
              dx = Math.cos(angle) * gap * 0.001;
              dy = Math.sin(angle) * gap * 0.001;
            }
            const push = 0.28 * (gap / Math.sqrt(dx * dx + dy * dy) - 1);
            force[a] += dx * push;
            force[a + 1] += dy * push;
            force[b] -= dx * push;
            force[b + 1] -= dy * push;
          }
        }
      }
      next[i] = head[key];
      head[key] = i;
    }
  }
  function attract() {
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
      const pull = (spring * Math.min(gap * 1.5, d - gap * lengths[i / 2])) / d;
      const fx = dx * pull,
        fy = dy * pull;
      force[a] += fx / degree[from];
      force[a + 1] += fy / degree[from];
      force[b] -= fx / degree[to];
      force[b + 1] -= fy / degree[to];
    }
  }

  function accumulate() {
    force.fill(0);
    separate();
    attract();
  }

  /** @param {number} percent */
  function resize(percent) {
    rest = bias = null;
    age = quiet = 0;
    spacing = percent;
    gap = (Math.min(0.72, 1.6 / Math.sqrt(count)) * spacing) / 100;
    side = Math.ceil(4 / gap) + 4;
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
    positions[held] = pin.x;
    positions[held + 1] = pin.y;
    velocity[held] = velocity[held + 1] = 0;
  }

  /** @param {number} held */
  function integrate(held) {
    // Damping removes oscillation. Cool the tail of a long adjustment so
    // even a frustrated cluster eventually settles and stops requesting work.
    const heat = Math.max(0, 1 - (age / settleSteps) ** 2);
    const limit = gap * 0.135;
    let fastest = 0;
    for (let i = 0; i < positions.length; i++) {
      if (i === held || i === held + 1) continue;
      const p = positions[i];
      const boundary = Math.max(0, Math.abs(p) - spacing / 100) * Math.sign(p);
      const restoring = rest
        ? bias[i] + 0.006 * (p - rest[i])
        : (degree[i >> 1] ? 0.002 * gap * p : 0) + 0.06 * boundary;
      const v = 0.76 * velocity[i] + heat * (force[i] - restoring);
      velocity[i] = Math.max(-limit, Math.min(limit, v));
      positions[i] += velocity[i];
      fastest = Math.max(fastest, Math.abs(velocity[i]));
    }
    quiet = fastest < gap * 0.001 ? quiet + 1 : 0;
    return ++age < settleSteps && quiet < quietSteps;
  }

  return function step(percent, pin) {
    const cold = !spacing || quiet >= quietSteps || age >= settleSteps;
    if (spacing !== percent) resize(percent);
    const held = pin ? 2 * pin.index : -2;
    if (pin) applyPin(pin, held, cold);
    accumulate();
    return integrate(held);
  };
}
if (typeof module !== 'undefined' && module.exports) module.exports = createLibraryForces;
