/* The page owns the last painted positions. The worker owns velocity and
   takes at most one request at a time, paced by the map's animation frame. */
const LibraryLive = (() => {
  const stepMs = 1000 / 60;
  function simulation({ positions, links }) {
    const step = createLibraryForces(positions, links);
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

  function create(tree, points, edges, saved, filters) {
    const list = [...points.values()];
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
    let links, stage, schedule, worker, fallback, pending, request, pin;
    let enabled = false,
      dragging = false,
      last = 0,
      spacing = saved?.spacing ?? 100;
    const scope = JSON.stringify(filters);
    let settled = !!saved?.settled && scope === saved.scope;
    let output = new Float32Array(list.length * 2);

    function dispose() {
      worker?.terminate();
      worker = fallback = request = pending = null;
      last = 0;
    }
    function receive(result) {
      pending = result;
      schedule();
    }
    function init() {
      if (!links) {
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
      return { positions, links };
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
        worker.onerror = worker.onmessageerror = (e) => {
          e.preventDefault();
          if (worker === current) local();
        };
        worker.postMessage(init());
        stage.dataset.physics = 'worker';
      } catch {
        local();
      } finally {
        if (url) URL.revokeObjectURL(url);
      }
    }
    function tick(now) {
      if (!enabled || settled) return;
      if (pending) {
        output = pending.output;
        // Pointer events between dispatch and paint take precedence.
        for (let i = 0; i < list.length; i++) {
          if (i === pin?.index) continue;
          list[i].x = output[2 * i];
          list[i].y = output[2 * i + 1];
        }
        if (pin === request.pin && !dragging) pin = null;
        settled = !pending.moving && !pin && request.spacing === spacing;
        request = pending = null;
        if (settled) {
          dispose();
          stage.dataset.physics = 'settled';
          return true;
        }
      }
      if (request) return;
      if (!worker && !fallback) start();
      // Integrate at 60 Hz with a short catch-up limit. A hidden tab must
      // never enqueue a backlog or fling records ahead when it reappears.
      const elapsed = last ? Math.min(3 * stepMs, now - last) : stepMs;
      // Allow for rounded animation timestamps, e.g. 16.6 ms at 60 Hz.
      const steps = Math.floor((elapsed + 0.2) / stepMs);
      if (!steps) {
        schedule();
        return;
      }
      last = now - Math.max(0, elapsed - steps * stepMs);
      if (!output.length) output = new Float32Array(list.length * 2);
      request = { spacing, pin, steps, output };
      if (worker) worker.postMessage(request, [output.buffer]);
      else receive(fallback(request));
    }
    function update(active, percent, selected) {
      if (percent !== spacing) {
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
      attach(parent, redraw) {
        stage = parent;
        schedule = redraw;
        if (worker || fallback) stage.dataset.physics = worker ? 'worker' : 'local';
      },
      tick,
      update,
      drag(point, x, y) {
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
        return { positions, spacing, settled, scope };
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
