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

  // The user keeps the first three places. Negative values precede retained
  // names. A saved choice wins a tie with an automatic recommendation.
  /** @param {MapPriority} hint @param {number} level */
  function promotion(hint, level) {
    if (!hint) return undefined;
    if (hint.level === 'landmark') return hint.reason === 'saved' ? -4 : -3;
    if (level > 0) return hint.reason === 'saved' ? -2 : -1;
    return undefined;
  }

  /**
   * @param {MapFrame} frame
   * @param {LabelOptions} options
   * @param {number} level
   * @param {LabelLayout} [saved]
   */
  function labelCandidates(
    frame,
    { selected, neighbours, aim, hovered, priorities, neighbourhood },
    level,
    saved,
  ) {
    const { width, height, points, project } = frame;
    const previous = new Map(saved?.slots.map((slot, i) => [slot.id, { ...slot, order: i }]));
    /** @type {Map<string,LabelCandidate>} */
    const candidates = new Map();
    // A crowded grid cell may normally yield just one higher-degree record.
    // Give promoted records their own pass, bounded per tier on large maps.
    const cellsPerTier = 16 * 12;
    const cells = priorities?.size > 160 ? new Uint8Array(cellsPerTier * 4) : null;
    /** @param {MapMark} point */
    function include(point, sample = false) {
      if (!point) return false;
      const { id, rank, note } = point;
      if (candidates.has(id)) return true;
      const { x, y } = project(point);
      if (x < 11 || y < 11 || x > width - 11 || y > height - 11) return false;
      const boost = promotion(priorities?.get(id), level);
      if (sample && cells) {
        const cell =
          Math.floor((16 * x) / width) +
          16 * Math.floor((12 * y) / height) +
          cellsPerTier * (4 + boost);
        if (cells[cell]) return false;
        cells[cell] = 1;
      }
      const old = previous.get(id);
      // Retain the anchor, but release an old promotion when zooming out
      // or restoring a camera after a filter or preference change.
      const retained = old?.promoted ? undefined : old?.order;
      const priority =
        id === selected
          ? -7
          : id === aim?.id
            ? -6
            : id === hovered
              ? -5
              : (boost ??
                retained ??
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
    if (neighbourhood) {
      for (const id of neighbourhood.roots) include(points.get(id));
      if (neighbourhood.nearby.size <= 512)
        for (const p of neighbourhood.nearby.values()) include(p);
    }
    for (const id of previous.keys()) include(points.get(id));
    if (priorities?.size) {
      for (const [id, hint] of priorities) {
        if (hint.level === 'landmark' || level > 0) include(points.get(id), true);
      }
    }
    // A hub can touch almost the entire graph. Let the same spatial
    // samples identify its visible neighbours instead of sorting them all.
    if ((!neighbourhood || neighbourhood.nearby.size > 512) && neighbours.size <= 512)
      for (const id of neighbours.keys()) include(points.get(id));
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
        if (!q) continue;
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

  // The index is saved with the camera. Prefer centred names, then slide
  // the name along its mark, and use the sides in tight vertical gaps.
  const anchors = [
    { side: 'below', align: 0.5 },
    { side: 'above', align: 0.5 },
    { side: 'below', align: 0.12 },
    { side: 'above', align: 0.12 },
    { side: 'below', align: 0.88 },
    { side: 'above', align: 0.88 },
    { side: 'right' },
    { side: 'left' },
  ];
  const offset = 8;
  /**
   * @param {LabelCandidate} point
   * @param {LabelSize} size
   * @param {number} anchor
   * @param {number} width
   * @returns {MapLabel}
   */
  function anchored({ id, x, y }, { w, h }, anchor, width) {
    const { side, align } = anchors[anchor];
    let left, top;
    if (side === 'left' || side === 'right') {
      left = Math.round(side === 'left' ? x - offset - w : x + offset);
      top = Math.round(y - h / 2);
    } else {
      left = Math.round(Math.max(3, Math.min(width - w - 3, x - w * align)));
      top = Math.round(side === 'above' ? y - offset - h : y + offset);
    }
    // Reserve space for the whole link, including the mark and its outline.
    const box = {
      left: Math.min(left, x - 11),
      right: Math.max(left + w, x + 11),
      top: Math.min(top, y - 11),
      bottom: Math.max(top + h, y + 11),
    };
    return { id, x, y, box, left, top, anchor };
  }

  // A ray can pass alongside the text, inside the combined bounding box.
  // Clip at the name only when the ray actually enters it.
  /** @param {MapLabel} p @param {number} x @param {number} y */
  function connectionDistance(p, x, y) {
    const dx = x < 0 ? p.box.left - p.x : p.box.right - p.x;
    const dy = y < 0 ? p.box.top - p.y : p.box.bottom - p.y;
    const extent = Math.min(Math.abs(dx / x), Math.abs(dy / y));
    const side = anchors[p.anchor].side;
    const toward = side === 'left' ? -x : side === 'right' ? x : side === 'above' ? -y : y;
    return toward * extent >= offset ? extent + 3 : 14;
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
      Math.max(4, Math.floor((width * height) / 54000)) + Math.min(24, level * 2),
    );

    // A narrow label wraps differently. Reconsider available space on
    // resize (including history restores) without changing the camera.
    const sameSize = saved?.width === width && saved.height === height;
    const pool = labelCandidates(frame, options, level, sameSize ? saved : undefined);
    const { candidates } = pool;
    let ranked = [...candidates.values()].sort((a, b) => a.priority - b.priority);

    distribute(ranked, frame, budget, neighbours);
    if (connections && level > 0 && points.size > 24) {
      connectedLabels(frame, ranked, connections, level, pool);
      ranked = [...candidates.values()].sort((a, b) => a.priority - b.priority);
    }
    // Save some spatially distributed candidates in case a dense hub uses
    // the entire shortlist but only two of its names can fit side by side.
    let ordered = ranked.slice(0, budget * 3);
    if (options.neighbourhood) {
      const { depth } = options.neighbourhood;
      // Preserve pointer targets and the existing ranking within each hop.
      // A retained name elsewhere must not displace a direct connection.
      /** @param {LabelCandidate} p */
      const tier = (p) => (p.priority <= -5 ? -1 : (depth.get(p.id) ?? frame.total));
      ranked.sort((a, b) => tier(a) - tier(b));
      ordered = [...new Set([...ranked.slice(0, budget * 2), ...ordered.slice(0, budget)])];
    }
    const sizes = measure(ordered.map((p) => p.id));
    const centre = candidates.get(selected)?.y ?? height / 2;
    /** @type {MapLabel[]} */
    const shown = [];
    for (const p of ordered) {
      if (shown.length >= budget) break;
      const { x, y, id } = p;
      const size = sizes.get(id);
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
      for (let i = -1; i < anchors.length; i++) {
        const anchor = i < 0 ? p.old?.anchor : i;
        if (!anchors[anchor] || (i >= 0 && i === p.old?.anchor)) continue;
        const label = anchored(p, size, anchor, width);
        const { box, left, top } = label;
        if (
          box.left < 2 ||
          box.right > width - 2 ||
          box.top < 2 ||
          box.bottom > height - 2 ||
          shown.some((q) => intersects(q.box, box, 4))
        )
          continue;
        // Leave room for verbs between a selection and its neighbours.
        // Prefer the outer side of each mark when both directions fit.
        const inside = y < centre ? 'below' : 'above';
        const inward = id !== selected && anchors[anchor].side === inside;
        let cost = anchor + (inward ? 2 : 0);
        if (points.size <= 24) {
          // Leave the other, still unlabelled dots visible on small maps.
          for (const other of candidates.values()) {
            if (
              other.id !== id &&
              other.x > left - 7 &&
              other.x < left + size.w + 7 &&
              other.y > top - 7 &&
              other.y < top + size.h + 7
            )
              cost += 10;
          }
        }
        if (cost >= best) continue;
        chosen = label;
        best = cost;
        if (anchor === p.old?.anchor || !cost) break;
      }
      if (chosen && (best < 10 || id === selected || id === aim?.id || id === hovered))
        shown.push(chosen);
    }
    const slots = shown.map(({ id, anchor }) =>
      promotion(options.priorities?.get(id), level) === undefined
        ? { id, anchor }
        : { id, anchor, promoted: true },
    );
    return { shown, saved: { width, height, level, slots } };
  }
  return { view, place, levelFor, intersects, connectionDistance };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapLayout;
