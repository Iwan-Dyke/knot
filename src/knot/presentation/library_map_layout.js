/* World positions come from the layout. Only names compete for screen space. */
const LibraryMapLayout = (() => {
  /** @param {LabelBox} a @param {LabelBox} b */
  const intersects = (a, b, pad = 0) =>
    a.left < b.right + pad &&
    a.right + pad > b.left &&
    a.top < b.bottom + pad &&
    a.bottom + pad > b.top;

  /** @param {number} radius @param {number} last */
  function levelFor(radius, last) {
    const level = Math.log(1 / radius) / Math.log(1.12);
    if (last == null) return Math.max(0, Math.round(level));
    return Math.max(0, level > last ? Math.floor(level + 0.22) : Math.ceil(level - 0.34));
  }

  // Shared by the GPU, the accessible labels, pointer picking and the
  // software renderer. Overview leaves enough room around the outer marks.
  /**
   * @param {number} width
   * @param {number} height
   * @param {MapCamera} camera
   * @param {Pick<MapTree,'regions'|'grids'>} tree
   * @param {MapPoints} points
   */
  function view(width, height, camera, tree, points, live = false) {
    const scale = 0.86 / camera.radius;
    const sx = (width * scale) / 2,
      sy = (height * scale) / 2;
    const ids = tree.regions.get('all').ids;
    const grids = tree.grids;
    /** @param {Point} p */
    const project = (p) => ({
      x: width / 2 + (p.x - camera.x) * sx,
      y: height / 2 + (p.y - camera.y) * sy,
    });
    /**
     * @param {SpatialGrid | null} grid
     * @param {number} x
     * @param {number} y
     * @param {number} w
     * @param {number} h
     * @param {VisitMark} each
     */
    function visit(grid, x, y, w, h, each) {
      if (!grid) {
        for (const p of points.values()) each(p);
        return;
      }
      const { side, cells } = grid;
      /** @param {number} n */
      const cell = (n) => Math.floor(((n + 1) * side) / 2);
      const x0 = Math.max(0, cell(x - w)),
        x1 = Math.min(side - 1, cell(x + w));
      const y0 = Math.max(0, cell(y - h)),
        y1 = Math.min(side - 1, cell(y + h));
      for (let j = y0; j <= y1; j++)
        for (let i = x0; i <= x1; i++) {
          const ranks = cells.get(j * side + i);
          if (!ranks) continue;
          for (const rank of ranks) {
            const p = points.get(ids[rank]);
            if (p && each(p)) break;
          }
        }
    }
    /**
     * @param {number} x
     * @param {number} y
     * @param {number} radius
     */
    function nearest(x, y, radius) {
      /** @type {MapMark | undefined} */
      let best,
        distance = radius * radius;
      visit(
        live ? null : grids.at(-1),
        camera.x + (x - width / 2) / sx,
        camera.y + (y - height / 2) / sy,
        radius / sx,
        radius / sy,
        (p) => {
          const dx = width / 2 + (p.x - camera.x) * sx - x;
          if (Math.abs(dx) > radius) return;
          const dy = height / 2 + (p.y - camera.y) * sy - y;
          const d = dx * dx + dy * dy;
          if (d < distance) {
            best = p;
            distance = d;
          }
        },
      );
      return best;
    }
    /** @param {VisitMark} each */
    function candidates(each) {
      if (live && points.size > 160) {
        // Moving points invalidate the static grids. Sample the first usable
        // record in each screen cell, in stable rank order, without sorting.
        const occupied = new Uint8Array(16 * 12);
        for (const p of points.values()) {
          const x = width / 2 + (p.x - camera.x) * sx;
          const y = height / 2 + (p.y - camera.y) * sy;
          if (x < 0 || x >= width || y < 0 || y >= height) continue;
          const key = Math.floor((16 * x) / width) + 16 * Math.floor((12 * y) / height);
          if (!occupied[key] && each(p)) occupied[key] = 1;
        }
        return;
      }
      const level = grids.find((g) => g.side >= 8 / camera.radius) || grids.at(-1);
      visit(
        points.size > 160 ? level : null,
        camera.x,
        camera.y,
        width / (2 * sx),
        height / (2 * sy),
        each,
      );
    }
    return {
      width,
      height,
      camera,
      points,
      scale,
      sx,
      sy,
      project,
      nearest,
      candidates,
      total: ids.length,
    };
  }

  /**
   * @param {MapFrame} frame
   * @param {LabelOptions} options
   * @param {LabelLayout} [saved]
   */
  function labelCandidates(frame, { selected, neighbours, aim, hovered }, saved) {
    const { width, height, points, project } = frame;
    const previous = new Map(saved?.slots.map((slot, i) => [slot.id, { ...slot, order: i }]));
    /** @type {Map<string,LabelCandidate>} */
    const candidates = new Map();
    /** @param {MapMark} point */
    function include(point) {
      if (!point) return false;
      const { id, rank, note } = point;
      if (candidates.has(id)) return true;
      const { x, y } = project(point);
      if (x < 11 || y < 11 || x > width - 11 || y > height - 11) return false;
      const old = previous.get(id);
      const priority =
        id === selected
          ? -4
          : id === aim?.id
            ? -3
            : id === hovered
              ? -2
              : (old?.order ??
                100 +
                  (neighbours.get(id) ?? 8) +
                  (aim ? Math.hypot(x - aim.x, y - aim.y) / 100 + (note ? 0 : 1) : 0) +
                  (rank / frame.total) * 3);
      candidates.set(id, { id, x, y, priority, old });
      return true;
    }
    include(points.get(selected));
    include(points.get(aim?.id));
    include(points.get(hovered));
    for (const id of previous.keys()) include(points.get(id));
    // A hub can touch almost the entire graph. Let the same spatial
    // samples identify its visible neighbours instead of sorting them all.
    if (neighbours.size <= 512) for (const id of neighbours.keys()) include(points.get(id));
    frame.candidates(include);

    return { candidates, include };
  }

  /**
   * @param {LabelCandidate[]} ranked
   * @param {MapFrame} frame
   * @param {number} budget
   * @param {Map<string,number>} neighbours
   */
  function distribute(ranked, frame, budget, neighbours) {
    const { width, height, points } = frame;
    // Give every part of a busy view a name before using more slots in
    // one cluster. Rank, pointer and prior names still win within an area.
    if (points.size > 24) {
      const columns = Math.max(3, Math.ceil(Math.sqrt((budget * width) / height)));
      const rows = Math.max(3, Math.ceil(budget / columns));
      /** @type {Map<number,number>} */
      const occupied = new Map();
      for (const p of ranked) {
        const area =
          Math.floor((p.x / width) * columns) + Math.floor((p.y / height) * rows) * columns;
        const n = occupied.get(area) || 0;
        occupied.set(area, n + 1);
        if (p.priority >= 100) p.priority += n * (neighbours.has(p.id) ? 3 : 12);
      }
      ranked.sort((a, b) => a.priority - b.priority);
    }
  }

  /**
   * @param {MapFrame} frame
   * @param {LabelCandidate[]} ranked
   * @param {Map<string,LibraryEdge[]>} connections
   * @param {number} level
   * @param {ReturnType<typeof labelCandidates>} pool
   */
  function connectedLabels(frame, ranked, connections, level, pool) {
    const { points, project, width, height } = frame;
    const { include, candidates } = pool;
    // On a dense live network the highest ranked names may be unrelated.
    // As space opens, favour a connected endpoint near each leading name.
    // Only actual filtered links can supply these additional candidates.
    const desired = Math.min(width, height) * 0.45;
    for (const p of ranked.slice(0, Math.min(5, level + 1))) {
      let best,
        error = Infinity;
      const edges = connections.get(p.id) || [];
      for (let i = 0; i < Math.min(512, edges.length); i++) {
        const e = edges[i];
        const q = points.get(e.from === p.id ? e.to : e.from);
        const { x, y } = project(q);
        if (x < 11 || y < 11 || x > width - 11 || y > height - 11) continue;
        const d = Math.hypot(p.x - x, p.y - y);
        if (d > 70 && Math.abs(desired - d) < error) {
          best = q;
          error = Math.abs(desired - d);
        }
      }
      if (best && include(best)) {
        const q = candidates.get(best.id);
        q.priority = Math.min(q.priority, Math.max(0, p.priority) + 0.5);
      }
    }
  }

  /**
   * @param {MapFrame} frame
   * @param {LabelOptions} options
   * @param {LabelLayout} [saved]
   */
  function place(frame, options, saved) {
    const { selected, measure, aim, hovered, neighbours, connections } = options;
    const { width, height, camera, points } = frame;
    const level = levelFor(camera.radius, saved?.level);
    const budget = Math.min(
      40,
      Math.max(4, Math.floor((width * height) / 76000)) + Math.min(24, level * 2),
    );

    const pool = labelCandidates(frame, options, saved);
    const { candidates } = pool;
    let ranked = [...candidates.values()].sort((a, b) => a.priority - b.priority);

    distribute(ranked, frame, budget, neighbours);
    if (connections && level > 0 && points.size > 24) {
      connectedLabels(frame, ranked, connections, level, pool);
      ranked = [...candidates.values()].sort((a, b) => a.priority - b.priority);
    }
    const ordered = ranked.slice(0, budget * 3);
    const sizes = measure(ordered.map((p) => p.id));
    /** @type {MapLabel[]} */
    const shown = [];
    for (const p of ordered) {
      if (shown.length >= budget) break;
      const { x, y, id } = p;
      const { w, h } = sizes.get(id);
      if (
        shown.some(
          (other) =>
            x > other.box.left - 9 &&
            x < other.box.right + 9 &&
            y > other.box.top - 9 &&
            y < other.box.bottom + 9,
        )
      )
        continue;
      let chosen,
        best = Infinity;
      // Try the last anchor first. A label can change side, a mark cannot.
      for (const anchor of [p.old?.anchor, 0, 1, 2, 3, 4, 5]) {
        if (anchor == null) continue;
        const align = [0.5, 0.18, 0.82][Math.floor(anchor / 2)];
        const left = Math.round(Math.max(3, Math.min(width - w - 3, x - w * align)));
        const top = Math.round(anchor % 2 ? y - 13 - h : y + 13);
        const box = {
          left,
          right: left + w,
          top: Math.min(top, y - 11),
          bottom: Math.max(top + h, y + 11),
        };
        if (box.top < 2 || box.bottom > height - 2 || shown.some((q) => intersects(q.box, box, 5)))
          continue;
        let cost = anchor;
        if (points.size <= 24) {
          // Leave the other, still unlabelled dots visible on small maps.
          for (const other of candidates.values()) {
            if (
              other.id !== id &&
              other.x > left - 7 &&
              other.x < left + w + 7 &&
              other.y > top - 7 &&
              other.y < top + h + 7
            )
              cost += 10;
          }
        }
        if (cost >= best) continue;
        chosen = { id, x, y, box, left, top, anchor };
        best = cost;
        if (anchor === p.old?.anchor || !cost) break;
      }
      if (chosen && (best < 10 || id === selected || id === aim?.id || id === hovered))
        shown.push(chosen);
    }
    return { shown, saved: { level, slots: shown.map(({ id, anchor }) => ({ id, anchor })) } };
  }
  return { view, place, levelFor, intersects };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapLayout;
