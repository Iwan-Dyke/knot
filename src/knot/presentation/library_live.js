/* The page owns the last painted positions. The worker owns velocity and
   takes at most one request at a time, paced by the map's animation frame. */
const LibraryLive = (() => {
  const stepMs = 1000 / 60;
  /** @param {SimulationInput} input @returns {Simulation} */
  function simulation({ positions, links, ...geometry }) {
    const step = createLibraryForces(positions, links, geometry);
    return ({ spacing, pin, steps, output }) => {
      let moving;
      for (let i = 0; i < steps; i++) {
        moving = step(spacing, pin);
        if (!moving) break;
      }
      output.set(positions);
      return { output, moving };
    };
  }

  /**
   * @param {MapTree} tree
   * @param {MapMark[]} list
   * @param {LivePositions} saved
   */
  function restorePositions(tree, list, saved) {
    // Index snapshots by stable rank, including temporarily filtered records.
    // Only visible records and eligible springs participate in the simulation.
    const stored = saved?.positions || new Float32Array(tree.positions.size * 2);
    if (!saved)
      tree.regions.get('all').ids.forEach((id, i) => {
        const p = tree.positions.get(id);
        stored[2 * i] = p.x;
        stored[2 * i + 1] = p.y;
      });
    for (const p of list) {
      p.x = stored[2 * p.rank];
      p.y = stored[2 * p.rank + 1];
    }
    return stored;
  }

  /**
   * @param {MapTree} tree
   * @param {MapPoints} points
   * @param {LibraryEdge[]} edges
   * @param {LivePositions} saved
   * @param {LibraryFilters} filters
   */
  function create(tree, points, edges, saved, filters) {
    const list = [...points.values()];

    const stored = restorePositions(tree, list, saved);
    /** @type {Uint32Array} */
    let links;
    /** @type {Float32Array} */
    let seeds;
    /** @type {HTMLElement} */
    let stage;
    /** @type {()=>void} */
    let schedule;
    /** @type {Worker} */
    let worker;
    /** @type {Simulation} */
    let fallback;
    /** @type {SimulationFrame} */
    let pending;
    /** @type {SimulationStep} */
    let request;
    /** @type {DragPin} */
    let pin;
    let enabled = false,
      dragging = false,
      last = 0,
      spacing = saved?.spacing ?? 100;
    const scope = JSON.stringify(filters);
    let settled = !!saved?.settled && scope === saved.scope;
    // Resume the initial spread and cooling at the last painted step.
    // A negative step marks completion or an explicit adjustment by the reader.
    let openingStep = saved?.scope === scope ? saved.openingStep : 0;
    let output = new Float32Array(list.length * 2);

    function dispose() {
      worker?.terminate();
      worker = fallback = request = pending = null;
      last = 0;
    }
    /** @param {SimulationFrame} result */
    function receive(result) {
      pending = result;
      schedule();
    }
    function init() {
      if (!links) {
        // A paused or restored worker needs the same reference for ordering
        // clusters, even when the current positions are still in flight.
        seeds = new Float32Array(list.length * 2);
        for (const p of list) {
          const seed = tree.positions.get(p.id);
          seeds[2 * p.index] = seed.x;
          seeds[2 * p.index + 1] = seed.y;
        }
        links = new Uint32Array(edges.length * 2);
        edges.forEach((e, i) => {
          links[i * 2] = points.get(e.from).index;
          links[i * 2 + 1] = points.get(e.to).index;
        });
      }
      const positions = new Float32Array(list.length * 2);
      for (const p of list) {
        positions[p.index * 2] = p.x;
        positions[p.index * 2 + 1] = p.y;
      }
      const aspect = stage.clientWidth / Math.max(1, stage.clientHeight) || 1;
      return { positions, links, seeds, aspect, openingStep };
    }
    function local() {
      dispose();
      fallback = simulation(init());
      stage.dataset.physics = 'local';
      schedule();
    }
    function start() {
      let url;
      try {
        const script = new Blob(
          [
            groupLibraryRecords.toString(),
            '\n',
            planLibraryClusters.toString(),
            '\n',
            createLibraryForces.toString(),
            '\n',
            simulation.toString(),
            '\nlet run; self.onmessage = ({data}) => {',
            'if (data.links) { run = simulation(data); return; }',
            'const result = run(data); self.postMessage(result, [result.output.buffer]); };',
          ],
          { type: 'text/javascript' },
        );
        url = URL.createObjectURL(script);
        const current = new Worker(url, { name: 'KNOT live network' });
        worker = current;
        worker.onmessage = (e) => {
          if (worker === current) receive(e.data);
        };
        /** @param {Event} e */
        function recover(e) {
          e.preventDefault();
          if (worker === current) local();
        }
        worker.onerror = worker.onmessageerror = recover;
        worker.postMessage(init());
        stage.dataset.physics = 'worker';
      } catch {
        local();
      } finally {
        if (url) URL.revokeObjectURL(url);
      }
    }

    function applyFrame() {
      output = pending.output;
      // Pointer events between dispatch and paint take precedence.
      for (let i = 0; i < list.length; i++) {
        if (i === pin?.index) continue;
        list[i].x = output[2 * i];
        list[i].y = output[2 * i + 1];
      }
      if (pin === request.pin && !dragging) pin = null;
      settled = !pending.moving && !pin && request.spacing === spacing;
      if (settled) openingStep = -1;
      else if (openingStep >= 0) openingStep += request.steps;
      request = pending = null;
      if (settled) {
        dispose();
        stage.dataset.physics = 'settled';
      }
      return settled;
    }
    /** @param {number} now */
    function tick(now) {
      if (!enabled || settled) return false;

      if (pending && applyFrame()) return true;
      if (request) return false;
      if (!worker && !fallback) start();
      // Integrate at 60 Hz with a short catch-up limit. A hidden tab must
      // never enqueue a backlog or fling records ahead when it reappears.
      const elapsed = last ? Math.min(3 * stepMs, now - last) : stepMs;
      // Allow for rounded animation timestamps, e.g. 16.6 ms at 60 Hz.
      const steps = Math.floor((elapsed + 0.2) / stepMs);
      if (!steps) {
        schedule();
        return false;
      }
      last = now - Math.max(0, elapsed - steps * stepMs);
      if (!output.length) output = new Float32Array(list.length * 2);
      request = { spacing, pin, steps, output };
      if (worker) worker.postMessage(request, [output.buffer]);
      else receive(fallback(request));
      return false;
    }
    /**
     * @param {boolean} active
     * @param {number} percent
     * @param {string} selected
     */
    function update(active, percent, selected) {
      if (percent !== spacing) {
        openingStep = -1;
        if (!active) {
          const centre = points.get(selected) || { x: 0, y: 0 };
          for (const p of list) {
            p.x = centre.x + ((p.x - centre.x) * percent) / spacing;
            p.y = centre.y + ((p.y - centre.y) * percent) / spacing;
          }
        }
        spacing = percent;
        settled = false;
      }
      enabled = active;
      if (!enabled) {
        pin = null;
        dispose();
        stage.dataset.physics = 'paused';
      } else if (settled) stage.dataset.physics = 'settled';
      schedule();
    }
    return {
      points,
      /** @param {HTMLElement} parent @param {()=>void} redraw */
      attach(parent, redraw) {
        stage = parent;
        schedule = redraw;
        if (worker || fallback) stage.dataset.physics = worker ? 'worker' : 'local';
      },
      tick,
      update,
      /**
       * @param {MapMark} point
       * @param {number} x
       * @param {number} y
       */
      drag(point, x, y) {
        openingStep = -1;
        // Seed a sleeping solver from the pose before the first displacement.
        if (enabled && settled) start();
        point.x = x;
        point.y = y;
        dragging = true;
        if (enabled) pin = { index: point.index, x, y };
        settled = false;
        schedule();
      },
      release() {
        dragging = false;
      },
      snapshot() {
        const positions = stored.slice();
        for (const p of list) {
          positions[p.rank * 2] = p.x;
          positions[p.rank * 2 + 1] = p.y;
        }
        return { positions, spacing, settled, scope, openingStep };
      },
      home() {
        let extent = spacing / 100;
        for (const p of list) extent = Math.max(extent, Math.abs(p.x), Math.abs(p.y));
        return { x: 0, y: 0, radius: extent };
      },
      stop() {
        enabled = false;
        dispose();
        stage.dataset.physics = 'stopped';
      },
    };
  }
  return { create };
})();
