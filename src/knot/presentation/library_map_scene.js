/* A screen-space separation threshold reveals previously crowded records as
   the camera approaches. Record coordinates and graph edges never change. */
const LibraryMapScene = (() => {
  function create(
    stage,
    tools,
    { tree, filtered, region, selected, locate, navigate, inspect, moved, start, saved },
  ) {
    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    stage.append(canvas);
    const ctx = canvas.getContext('2d'),
      colors = getComputedStyle(stage);
    const color = (name) => colors.getPropertyValue('--' + name).trim();
    const palette = {
      node: color('navigation'),
      note: color('accent'),
      edge: color('muted'),
      accent: color('accent'),
    };
    const ids = new Set(filtered.nodes.map((n) => n.id));
    const rank = tree.regions.get('all').ids.filter((id) => ids.has(id) && id !== selected);
    if (ids.has(selected)) rank.unshift(selected);
    const points = rank.map((id) => ({
      ...tree.positions.get(id),
      record: tree.byId.get(id),
      degree: filtered.adjacent.get(id)?.length || 0,
    }));
    const labels = new Map(),
      sizes = new Map(),
      presence = new Map();
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    // Parallel and opposite-direction relationships share a stroke. Inspecting
    // it exposes every original edge, with its own direction and evidence.
    const pairs = new Map();
    for (const edge of filtered.connections) {
      const key = JSON.stringify([edge.from, edge.to].sort());
      if (!pairs.has(key)) pairs.set(key, []);
      pairs.get(key).push(edge);
    }
    const minimum = Math.max(
      0.000001,
      Math.min(...[...tree.regions.values()].map((r) => r.radius)) * 0.12,
    );
    const home = { x: 0, y: 0, radius: 1 };
    const centre = tree.positions.get(selected) || region;
    const goal = saved || { x: centre.x, y: centre.y, radius: region.radius };
    let target = { ...goal },
      camera = { ...(reducedMotion.matches ? goal : start || goal) },
      frame = null,
      lastFrame = 0,
      direct = false,
      firstPaint = true,
      hovered = null,
      shown = [],
      drawnEdges = [],
      width,
      height;
    const pointers = new Map();
    let dragDistance = 0,
      touchLink = null;
    const zoomIn = LibraryDOM.button('Zoom in', () => zoom(1.6));
    const zoomOut = LibraryDOM.button('Zoom out', () => zoom(1 / 1.6));
    const fit = LibraryDOM.button('Fit whole graph', () => {
      target = { ...home };
      move();
    });
    const counts = LibraryDOM.element('span', undefined, 'map-count');
    const hint = 'Wheel or pinch to reveal nearby records · Drag to pan';
    const preview = LibraryDOM.element('div', hint, 'map-preview');
    tools.append(zoomIn, zoomOut, fit, counts);
    stage.after(preview);
    const pointAt = (p) => ({
      x: width / 2 + ((p.x - camera.x) * width * 0.39) / camera.radius,
      y: height / 2 + ((p.y - camera.y) * height * 0.39) / camera.radius,
    });
    // Input updates a destination. One animation callback samples all input
    // received since the last display frame, including translation and pinch.
    function schedule() {
      if (frame === null) frame = requestAnimationFrame(tick);
    }
    function tick(now) {
      frame = null;
      const dt = lastFrame ? Math.min(64, now - lastFrame) : 16;
      lastFrame = now;
      const distance = Math.hypot(target.x - camera.x, target.y - camera.y) / target.radius;
      const scale = Math.log(target.radius / camera.radius);
      const easing =
        !direct && !reducedMotion.matches && (distance > 0.0005 || Math.abs(scale) > 0.0005);
      if (easing) {
        const alpha = 1 - Math.exp(-dt / 48);
        const radius = camera.radius * Math.exp(scale * alpha);
        // Interpolating the centre by the radius change holds the world
        // coordinate under the pointer stationary throughout a wheel zoom.
        const k =
          Math.abs(scale) > 1e-7
            ? (radius - camera.radius) / (target.radius - camera.radius)
            : alpha;
        camera = {
          x: camera.x + (target.x - camera.x) * k,
          y: camera.y + (target.y - camera.y) * k,
          radius,
        };
      } else camera = { ...target };
      direct = false;
      const fading = paint(dt);
      if (easing || fading) schedule();
      else lastFrame = 0;
    }
    // Save the last target for Forward without cloning the graph on every frame.
    let pendingMove;
    function move() {
      schedule();
      clearTimeout(pendingMove);
      pendingMove = setTimeout(moved, 120);
    }
    function zoom(factor, x = width / 2, y = height / 2) {
      const radius = Math.max(minimum, Math.min(2.2, target.radius / factor));
      target.x += ((x - width / 2) * (target.radius - radius)) / (width * 0.39);
      target.y += ((y - height / 2) * (target.radius - radius)) / (height * 0.39);
      target.radius = radius;
      move();
    }
    function pan(dx, dy) {
      target.x -= (dx * target.radius) / (width * 0.39);
      target.y -= (dy * target.radius) / (height * 0.39);
      move();
    }
    function labelFor(record) {
      let link = labels.get(record.id);
      if (!link) {
        link = LibraryDOM.routeLink(record.title, locate(record.id), navigate);
        link.className = 'map-landmark';
        link.title = record.title;
        link.dataset.record = record.id;
        link.draggable = false;
        link.setAttribute('aria-current', String(record.id === selected));
        stage.append(link);
        labels.set(record.id, link);
      }
      return link;
    }
    function showLabels() {
      const boxes = [],
        used = new Set();
      // Reserve room for more names gradually as the map spreads out.
      const density = Math.max(0.5, Math.min(2, 1 / camera.radius));
      const budget = Math.max(4, Math.min(24, Math.floor((width * height * density) / 36000)));
      for (const p of shown) {
        if (used.size >= budget) break;
        const id = p.record.id;
        if (!sizes.has(id)) {
          const link = labelFor(p.record);
          sizes.set(id, { w: link.offsetWidth, h: link.offsetHeight });
        }
        const { w, h } = sizes.get(id);
        let placed = false;
        for (const [dx, dy] of [
          [8, -h / 2],
          [-8 - w, -h / 2],
          [-w / 2, 9],
          [-w / 2, -9 - h],
        ]) {
          const x = Math.max(1, Math.min(width - w - 1, p.x + dx)),
            y = p.y + dy;
          if (
            shown.some((q) => q.x > x - 7 && q.x < x + w + 7 && q.y > y - 7 && q.y < y + h + 7) ||
            y < 0 ||
            y + h > height ||
            boxes.some(
              (b) => x < b.x + b.w + 4 && b.x < x + w + 4 && y < b.y + b.h + 3 && b.y < y + h + 3,
            )
          )
            continue;
          const link = labelFor(p.record);
          link.style.transform = 'translate(' + x + 'px,' + y + 'px)';
          link.style.opacity = p.opacity;
          boxes.push({ x, y, w, h });
          used.add(id);
          placed = true;
          break;
        }
        if (!placed && labels.get(id) === document.activeElement)
          stage.focus({ preventScroll: true });
      }
      for (const [id, link] of labels)
        if (!used.has(id)) {
          link.remove();
          labels.delete(id);
        }
    }
    function paint(dt) {
      if (width !== stage.clientWidth) sizes.clear();
      width = stage.clientWidth;
      height = stage.clientHeight;
      if (!width || !height) return;
      const ratio = devicePixelRatio || 1;
      if (
        canvas.width !== Math.round(width * ratio) ||
        canvas.height !== Math.round(height * ratio)
      ) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      // Higher-degree records win collisions. Use nearby cells only.
      // Separate crowded marks sooner during a zoom. Rings indicate more
      // records in this patch of the map, never an inferred relationship.
      const gap = 18 + 26 * Math.min(1, camera.radius),
        cells = new Map(),
        visible = new Map();
      shown = [];
      drawnEdges = [];
      for (const node of points) {
        const p = pointAt(node);
        if (p.x < 5 || p.y < 5 || p.x > width - 5 || p.y > height - 5) continue;
        const col = Math.floor(p.x / gap),
          row = Math.floor(p.y / gap);
        let crowded;
        for (let i = col - 1; i <= col + 1 && !crowded; i++)
          for (let j = row - 1; j <= row + 1 && !crowded; j++)
            crowded = cells.get(i + ',' + j)?.find((q) => Math.hypot(p.x - q.x, p.y - q.y) < gap);
        if (crowded) {
          crowded.crowded = true;
          continue;
        }
        Object.assign(p, { record: node.record, degree: node.degree });
        const key = col + ',' + row;
        if (!cells.has(key)) cells.set(key, []);
        cells.get(key).push(p);
        visible.set(node.record.id, p);
        shown.push(p);
      }
      // Retiring dots continue to move with the camera until their links
      // and glyphs fade together. Only current dots participate in hit tests.
      const step = firstPaint || reducedMotion.matches ? 1 : dt / 100;
      firstPaint = false;
      let fading = false;
      for (const p of shown) {
        const old = presence.get(p.record.id)?.opacity || 0;
        p.opacity = Math.min(1, old + step);
        presence.set(p.record.id, p);
        if (p.opacity < 1) fading = true;
      }
      for (const [id, p] of presence) {
        if (visible.has(id)) continue;
        p.opacity -= step;
        if (p.opacity <= 0) presence.delete(id);
        else {
          Object.assign(p, pointAt(tree.positions.get(id)));
          fading = true;
        }
      }
      const hot = visible.get(hovered);
      const description = hot
        ? hot.record.title +
          ' · ' +
          hot.record.role +
          ' · ' +
          hot.degree +
          (hot.degree === 1 ? ' connection' : ' connections')
        : hint;
      if (preview.textContent !== description) preview.textContent = description;
      ctx.strokeStyle = palette.edge;
      ctx.lineWidth = 1;
      const strokes = Array.from({ length: 6 }, () => new Path2D());
      for (const edges of pairs.values()) {
        const edge = edges[0];
        const a = presence.get(edge.from),
          b = presence.get(edge.to);
        if (!a || !b || a === b) continue;
        const path = strokes[Math.min(5, Math.floor(Math.min(a.opacity, b.opacity) * 6))];
        path.moveTo(a.x, a.y);
        path.lineTo(b.x, b.y);
        if (visible.has(edge.from) && visible.has(edge.to)) drawnEdges.push({ a, b, edges });
      }
      strokes.forEach((path, i) => {
        ctx.globalAlpha = (0.46 * (i + 1)) / strokes.length;
        ctx.stroke(path);
      });
      if (hot) {
        ctx.beginPath();
        for (const { a, b } of drawnEdges) {
          if (a !== hot && b !== hot) continue;
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
        }
        ctx.strokeStyle = palette.accent;
        ctx.globalAlpha = 0.95;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.lineWidth = 1;
      }
      for (const p of presence.values()) {
        ctx.globalAlpha = p.opacity;
        const r = p.record.id === selected ? 7 : Math.min(6, 2.6 + Math.log1p(p.degree) * 0.65);
        ctx.fillStyle = p.record.role === 'note' ? palette.note : palette.node;
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, 2 * Math.PI);
        ctx.fill();
        if (p.crowded) {
          ctx.strokeStyle = palette.edge;
          ctx.setLineDash([2, 3]);
          ctx.beginPath();
          ctx.arc(p.x, p.y, r + 6, 0, 2 * Math.PI);
          ctx.stroke();
          ctx.setLineDash([]);
        }
        if (p.record.id === selected || p === hot) {
          ctx.strokeStyle = palette.node;
          ctx.beginPath();
          ctx.arc(p.x, p.y, r + 3, 0, 2 * Math.PI);
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
      showLabels();
      const message =
        Math.round(100 / camera.radius) +
        '% · ' +
        shown.length +
        (shown.length === 1 ? ' node in view' : ' nodes in view');
      if (counts.textContent !== message) counts.textContent = message;
      zoomIn.disabled = camera.radius <= minimum;
      zoomOut.disabled = camera.radius >= 2.2;
      return fading;
    }
    function local(e) {
      const r = stage.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    }
    function choose(p) {
      const node = shown.find((n) => Math.hypot(n.x - p.x, n.y - p.y) <= 10);
      if (node) {
        navigate(locate(node.record.id));
        return;
      }
      let nearest = null,
        distance = 5;
      for (const line of drawnEdges) {
        const { a, b } = line,
          dx = b.x - a.x,
          dy = b.y - a.y;
        const t = Math.max(
          0,
          Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy)),
        );
        const d = Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
        if (d < distance) {
          distance = d;
          nearest = line.edges;
        }
      }
      if (nearest) inspect(nearest);
    }
    stage.addEventListener(
      'wheel',
      (e) => {
        if (e.ctrlKey || e.metaKey || !e.deltaY) return;
        e.preventDefault();
        const p = local(e);
        const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? height : 1);
        zoom(Math.exp(-Math.max(-300, Math.min(300, delta)) * 0.0035), p.x, p.y);
      },
      { passive: false },
    );
    stage.addEventListener('keydown', (e) => {
      if (e.target !== stage) return;
      const delta = {
        ArrowRight: [-70, 0],
        ArrowLeft: [70, 0],
        ArrowDown: [0, -70],
        ArrowUp: [0, 70],
      }[e.key];
      if (delta) pan(...delta);
      else if (e.key === '+' || e.key === '=') zoom(1.6);
      else if (e.key === '-') zoom(1 / 1.6);
      else if (e.key === 'Home') fit.click();
      else return;
      e.preventDefault();
    });
    stage.addEventListener('pointerdown', (e) => {
      const link = e.target.closest('a');
      if (e.button !== 0 || (link && e.pointerType !== 'touch')) return;
      if (!pointers.size) {
        target = { ...camera };
        direct = true;
        dragDistance = 0;
        touchLink = link;
      } else dragDistance = 4;
      pointers.set(e.pointerId, local(e));
      stage.setPointerCapture(e.pointerId);
    });
    function highlight(id) {
      if (id === hovered) return;
      hovered = id;
      schedule();
    }
    stage.addEventListener('pointerleave', () => highlight(null));
    stage.addEventListener('focusin', (e) => highlight(e.target.dataset.record || null));
    stage.addEventListener('focusout', () => highlight(null));
    stage.addEventListener('pointermove', (e) => {
      const old = pointers.get(e.pointerId);
      if (!old) {
        if (!pointers.size && e.pointerType === 'mouse') {
          const p = local(e);
          highlight(
            e.target.dataset.record ||
              shown.find((n) => Math.hypot(n.x - p.x, n.y - p.y) <= 11)?.record.id ||
              null,
          );
        }
        return;
      }
      const p = local(e),
        dx = p.x - old.x,
        dy = p.y - old.y;
      pointers.set(e.pointerId, p);
      direct = true;
      dragDistance += Math.hypot(dx, dy);
      if (pointers.size === 2) {
        const other = [...pointers.entries()].find(([id]) => id !== e.pointerId)[1];
        const before = Math.hypot(old.x - other.x, old.y - other.y),
          after = Math.hypot(p.x - other.x, p.y - other.y);
        if (before > 1 && after > 1) {
          pan(dx / 2, dy / 2);
          zoom(after / before, (p.x + other.x) / 2, (p.y + other.y) / 2);
        }
      } else if (dragDistance > 3) pan(dx, dy);
    });
    stage.addEventListener('pointerup', (e) => {
      if (!pointers.delete(e.pointerId)) return;
      if (!pointers.size && dragDistance < 4) {
        if (touchLink) touchLink.click();
        else choose(local(e));
        direct = false;
      }
    });
    stage.addEventListener('pointercancel', (e) => pointers.delete(e.pointerId));
    paint(0);
    const observer = new ResizeObserver(schedule);
    observer.observe(stage);
    if (start) schedule();
    return {
      camera: () => ({ ...camera }),
      savedCamera: () => ({ ...target }),
      stop: () => {
        clearTimeout(pendingMove);
        cancelAnimationFrame(frame);
        observer.disconnect();
      },
    };
  }
  return { create };
})();
