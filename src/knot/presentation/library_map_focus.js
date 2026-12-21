/* A selection changes what stands out, never the layout or the live springs. */
const LibraryMapFocus = (() => {
  /**
   * Walk the eligible links in both directions. Multiple claims still have
   * their own arrows, but reaching the same record only costs one place.
   * @param {MapSelection} selection
   * @param {MapPoints} points
   * @param {Map<string, LibraryEdge[]>} adjacent
   */
  function trace({ id, extra, hops }, points, adjacent) {
    const roots = new Set([id, ...extra.filter((key) => points.has(key))]);
    const depth = new Map([...roots].map((key) => [key, 0]));
    /** @type {MapPoints} */
    const nearby = new Map();
    let reach = 0;
    // Map iterators visit newly appended entries in breadth-first order.
    for (const [key, distance] of depth) {
      nearby.set(key, points.get(key));
      // The current ring is complete before its first member is visited.
      // Offer the next hop only when it can reveal a new record.
      if (distance === (hops ?? 1)) {
        if (
          reach === distance &&
          adjacent.get(key)?.some((e) => !depth.has(e.from) || !depth.has(e.to))
        )
          reach++;
        continue;
      }
      for (const edge of adjacent.get(key) || []) {
        const other = edge.from === key ? edge.to : edge.from;
        if (!depth.has(other)) {
          reach = distance + 1;
          depth.set(other, reach);
        }
      }
    }
    /** @param {LibraryEdge} edge */
    const direct = (edge) => roots.has(edge.from) || roots.has(edge.to);
    /** @param {LibraryEdge} edge */
    const includes = (edge) =>
      nearby.has(edge.from) &&
      nearby.has(edge.to) &&
      (direct(edge) || depth.get(edge.from) !== depth.get(edge.to));
    return { roots, depth, nearby, direct, includes, reach, only: hops !== null };
  }

  /**
   * Fit the real positions once, on isolation or a change of distance.
   * Leave a margin for names. A lone point has no useful zoom scale.
   * @param {MapPoints} points
   * @param {number} radius
   * @param {number} minimum
   * @param {number} maximum
   */
  function frame(points, radius, minimum, maximum) {
    let left = Infinity,
      right = -Infinity,
      top = Infinity,
      bottom = -Infinity;
    for (const { x, y } of points.values()) {
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
    const span = Math.max(right - left, bottom - top);
    return {
      x: (left + right) / 2,
      y: (top + bottom) / 2,
      radius: span ? Math.min(maximum, Math.max(minimum, span * 0.58)) : radius,
    };
  }

  /**
   * The existing legend doubles as the distance readout. Keep the default
   * map free of controls until there is a record to explore.
   * @param {Element} legend
   * @param {MapSelection} selection
   * @param {MapPoints} points
   * @param {Map<string, LibraryEdge[]>} adjacent
   * @param {()=>void} changed
   */
  function create(legend, selection, points, adjacent, changed) {
    const { element } = LibraryDOM;
    const group = element('div', undefined, 'map-focus');
    const distance = element('select');
    distance.setAttribute('aria-label', 'Show records around the selection');
    const hint = element('span', undefined, 'map-focus-hint');
    const added = element('span', 'Also selected. Shift+Enter removes this record.');
    added.id = 'map-added-description';
    added.hidden = true;
    const status = element('span', undefined, 'map-focus-status');
    status.setAttribute('role', 'status');
    group.append(hint, distance, added, status);
    legend.append(group);
    let current = trace(selection, points, adjacent);
    let instructions = '';

    function describe() {
      const { hops } = selection;
      const { roots, nearby, only, reach } = current;
      const count = nearby.size.toLocaleString();
      const gesture = matchMedia('(pointer: coarse)').matches
        ? 'Hold to add'
        : 'Shift-click to add';
      const adding = roots.size > 1 ? roots.size + ' selected' : gesture;
      instructions = (only ? 'Esc to show context' : 'Select again to isolate') + ' · ' + adding;
      distance.title =
        count +
        ' of ' +
        points.size.toLocaleString() +
        (only ? ' records shown' : ' records highlighted');
      status.textContent = roots.size + ' selected. ' + distance.title;
      distance.replaceChildren(
        new Option(only ? 'Highlight neighbours' : count + ' highlighted', ''),
        new Option('Selected only', '0'),
      );
      // Keep a saved distance selected even if filters shorten the path.
      for (let i = 1; i <= Math.max(hops ?? 0, reach); i++) {
        const steps = i + (i === 1 ? ' hop' : ' hops');
        distance.add(
          new Option(i === hops ? steps + ' · ' + count + ' shown' : 'Within ' + steps, String(i)),
        );
      }
      distance.value = only ? String(hops) : '';
    }
    function update() {
      current = trace(selection, points, adjacent);
      describe();
      changed();
    }
    distance.addEventListener('change', () => {
      selection.hops = distance.value === '' ? null : Number(distance.value);
      update();
    });
    distance.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && current.only) {
        selection.hops = null;
        update();
      }
    });
    describe();
    return {
      get current() {
        return current;
      },
      /** @param {boolean} visible */
      inView(visible) {
        const text = visible ? instructions : 'No labels in view · Use Overview';
        if (hint.textContent !== text) hint.textContent = text;
      },
      toggle() {
        selection.hops = current.only ? null : Math.min(1, current.reach);
        update();
      },
      /** @param {string} id */
      add(id) {
        if (id === selection.id || !points.has(id)) return;
        selection.extra = current.roots.has(id)
          ? selection.extra.filter((key) => key !== id)
          : [...selection.extra, id];
        update();
      },
    };
  }
  return { trace, frame, create };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapFocus;
