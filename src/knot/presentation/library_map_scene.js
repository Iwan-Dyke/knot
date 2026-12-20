/* One camera for overview, selected records and live neighbourhood detail. */
const LibraryMapScene = (() => {
  const { element, button, routeLink } = LibraryDOM;
  function create(
    stage,
    tools,
    {
      tree,
      filtered,
      region,
      selected,
      overview,
      navigate,
      inspect,
      preview,
      moved,
      onFrame,
      fit,
      start,
      saved,
      inspected,
    },
  ) {
    const canvas = element('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    stage.append(canvas);
    const ctx = canvas.getContext('2d'),
      colors = getComputedStyle(stage);
    const color = (name) => colors.getPropertyValue('--' + name).trim();
    const palette = {
      node: color('entity'),
      note: color('navigation'),
      edge: color('muted'),
      navigation: color('navigation'),
      accent: color('accent'),
    };
    const ids = new Set(filtered.nodes.map((n) => n.id));
    const neighbours = new Set();
    for (const edge of filtered.adjacent.get(selected) || [])
      neighbours.add(edge.from === selected ? edge.to : edge.from);
    const points = tree.regions
      .get('all')
      .ids.filter((id) => ids.has(id) || id === selected)
      .map((id) => ({
        ...tree.positions.get(id),
        id,
        note: tree.byId.get(id).role === 'note',
        linked: neighbours.has(id),
      }));
    const labels = new Map(),
      verbs = new Map(),
      sizes = new Map(),
      piles = new Map();
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const minimum = Math.max(
      0.000001,
      Math.min(...[...tree.regions.values()].map((r) => r.radius)) * 0.12,
    );
    const home = { x: 0, y: 0, radius: 1 };
    const centre = tree.positions.get(selected) || region;
    const goal =
      saved?.camera ||
      (overview
        ? home
        : {
            x: centre.x,
            y: centre.y,
            radius: Math.min(0.89, region.radius),
          });
    let target = { ...goal },
      camera = { ...(reducedMotion.matches ? goal : start || goal) },
      frame = null,
      lastFrame = 0,
      direct = false,
      firstPaint = true,
      hovered = null,
      layout = saved?.layout,
      aim,
      shown = [],
      drawnEdges = [],
      width,
      height;
    const pointers = new Map();
    let dragDistance = 0,
      touchLink = null;
    const zoomIn = button('+', () => zoom(1.15));
    const zoomOut = button('−', () => zoom(1 / 1.15));
    zoomIn.setAttribute('aria-label', 'Zoom in');
    zoomOut.setAttribute('aria-label', 'Zoom out');
    const counts = element('span', undefined, 'map-count');
    tools.replaceChildren(zoomOut, counts, zoomIn);
    const grouped = element('span', undefined, 'map-grouped');
    stage.nextElementSibling.append(grouped);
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
    function zoom(factor, x, y) {
      const anchor = shown.find((p) =>
        x == null
          ? p.id === selected
          : x >= p.box.left && x <= p.box.right && y >= p.box.top && y <= p.box.bottom,
      );
      // Labels stay the same size on screen. Scale around their mark, or
      // each notch multiplies the distance between the pointer and the mark.
      // A pinch still follows the moving midpoint of the two fingers.
      if (anchor && pointers.size < 2) {
        x = anchor.x;
        y = anchor.y;
      }
      x ??= width / 2;
      y ??= height / 2;
      aim = { x, y, id: anchor?.id };
      const radius = Math.max(minimum, Math.min(1.6, target.radius / factor));
      target.x += ((x - width / 2) * (target.radius - radius)) / (width * 0.39);
      target.y += ((y - height / 2) * (target.radius - radius)) / (height * 0.39);
      target.radius = radius;
      move();
    }
    function pan(dx, dy) {
      target.x -= (dx * target.radius) / (width * 0.39);
      target.y -= (dy * target.radius) / (height * 0.39);
      aim = null;
      move();
    }
    function labelFor(id) {
      let link = labels.get(id);
      if (!link) {
        const record = tree.byId.get(id);
        link = routeLink(record.title, { view: 'graph', id }, navigate);
        link.className = 'map-landmark';
        link.title = record.title;
        link.setAttribute('aria-label', record.title + ', ' + record.role);
        link.dataset.record = id;
        link.dataset.role = record.role;
        link.draggable = false;
        link.setAttribute('aria-current', String(id === selected));
        labels.set(id, link);
        stage.append(link);
      }
      return link;
    }
    function verbFor(edge, parallel) {
      let el = verbs.get(edge.id);
      if (!el) {
        const verb = LibraryMapEdges.verb(edge);
        el = button(verb, () => inspect(edge.id));
        el.className = 'map-verb';
        el.dataset.edge = edge.id;
        el.dataset.kind = edge.navigation ? 'navigation' : 'claim';
        const review = edge.navigation ? 'Saved navigation' : edge.status + ' · ' + edge.origin;
        if (parallel) el.append(element('small', edge.navigation ? 'Navigation' : edge.status));
        el.setAttribute(
          'aria-label',
          'Inspect ' +
            tree.byId.get(edge.from).title +
            ' → ' +
            verb +
            ' → ' +
            tree.byId.get(edge.to).title +
            ' · ' +
            review,
        );
        verbs.set(edge.id, el);
        stage.append(el);
      }
      return el;
    }
    function measure(key, create) {
      if (!sizes.has(key)) {
        const el = create();
        sizes.set(key, { w: el.offsetWidth, h: el.offsetHeight });
      }
      return sizes.get(key);
    }
    function position(el, left, top, opacity) {
      el.style.transform = 'translate(' + Math.round(left) + 'px,' + Math.round(top) + 'px)';
      el.style.opacity = opacity;
    }
    function retire(elements, wanted) {
      for (const [id, el] of elements) {
        if (wanted.has(id)) continue;
        if (el === document.activeElement) stage.focus({ preventScroll: true });
        el.remove();
        elements.delete(id);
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
      const placement = LibraryMapLayout.place(
        {
          width,
          height,
          selected,
          points,
          measure: (id) => measure(id, () => labelFor(id)),
        },
        camera,
        layout,
        aim,
      );
      layout = placement.saved;
      const opacity = new Map(shown.map((p) => [p.id, p.opacity]));
      const visible = new Map();
      shown = placement.shown;
      const step = firstPaint || reducedMotion.matches ? 1 : dt / 125;
      firstPaint = false;
      let fading = false;
      const counted = new Set();
      for (const p of shown) {
        visible.set(p.id, p);
        p.opacity = Math.min(1, (opacity.get(p.id) || 0) + step);
        if (p.opacity < 1) fading = true;
        const label = labelFor(p.id);
        position(label, p.left, p.top, p.opacity);
      }
      retire(labels, visible);
      drawnEdges = LibraryMapEdges.curves(
        shown,
        filtered.adjacent,
        selected,
        (edge, parallel) => measure(edge.id, () => verbFor(edge, parallel)),
        width,
        height,
      );
      const named = new Set();
      const obstacles = shown.map((p) => ({
        left: p.left,
        right: p.box.right,
        top: p.top,
        bottom: p.top + sizes.get(p.id).h,
      }));
      for (const line of [...drawnEdges].reverse()) {
        const { edge, label, parallel } = line;
        const hot =
          edge.id === inspected ||
          edge.id === hovered?.edge ||
          (hovered?.record && (edge.to === hovered.record || edge.from === hovered.record));
        const alpha = Math.min(visible.get(edge.from).opacity, visible.get(edge.to).opacity);
        LibraryMapEdges.paint(ctx, line, palette, hot, alpha);
        const { x, y } = line.tip;
        obstacles.push({ left: x - 5, top: y - 5, right: x + 5, bottom: y + 5 });
        if (label) {
          obstacles.push(label);
          const el = verbFor(edge, parallel);
          el.classList.toggle('map-hot', !!hot);
          el.setAttribute('aria-pressed', String(edge.id === inspected));
          position(el, label.left, label.top, alpha);
          named.add(edge.id);
        }
      }
      retire(verbs, named);
      for (const p of shown) {
        const badge = p.grouped && LibraryMapLayout.badge(p, obstacles, width, height);
        if (badge) {
          obstacles.push(badge);
          let pile = piles.get(p.id);
          if (!pile) {
            pile = element('span', undefined, 'map-pile');
            pile.setAttribute('aria-hidden', 'true');
            piles.set(p.id, pile);
            stage.append(pile);
          }
          const more = '+' + p.grouped;
          if (pile.textContent !== more) pile.textContent = more;
          position(pile, badge.left, badge.top, p.opacity);
          counted.add(p.id);
        }
        ctx.globalAlpha = p.opacity;
        const active = p.id === selected;
        const note = tree.byId.get(p.id).role === 'note';
        const r = active ? 8 : 6;
        ctx.fillStyle = note ? palette.note : palette.node;
        ctx.beginPath();
        if (note) ctx.rect(p.x - r, p.y - r, 2 * r, 2 * r);
        else ctx.arc(p.x, p.y, r, 0, 2 * Math.PI);
        ctx.fill();
        if (active || p.id === hovered?.record) {
          ctx.strokeStyle = active ? palette.accent : palette.edge;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(p.x, p.y, r + 4, 0, 2 * Math.PI);
          ctx.stroke();
        }
      }
      retire(piles, counted);
      ctx.globalAlpha = 1;
      const scale = 1 / camera.radius;
      const message = scale >= 10 ? Math.round(scale) + '×' : Math.round(scale * 100) + '%';
      if (counts.textContent !== message) counts.textContent = message;
      const detail = placement.grouped
        ? placement.grouped + ' grouped · Zoom for more'
        : shown.length
          ? 'Drag to pan · Wheel or pinch to zoom'
          : 'No records in view · Use Overview';
      if (grouped.textContent !== detail) grouped.textContent = detail;
      zoomIn.disabled = camera.radius <= minimum;
      zoomOut.disabled = camera.radius >= 1.6;
      onFrame(
        shown.map((p) => tree.byId.get(p.id)),
        drawnEdges.map((l) => l.edge),
      );
      return fading;
    }
    function local(e) {
      const r = stage.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    }
    function at(p) {
      const node = shown.find((n) => Math.hypot(n.x - p.x, n.y - p.y) <= 13);
      if (node) return { record: node.id };
      const ratio = devicePixelRatio || 1;
      ctx.lineWidth = 10;
      const line = drawnEdges.find((l) => ctx.isPointInStroke(l.path, p.x * ratio, p.y * ratio));
      return line ? { edge: line.edge.id } : null;
    }
    function choose(p) {
      const item = at(p);
      if (item?.record) navigate({ view: 'graph', id: item.record });
      else if (item?.edge) inspect(item.edge);
    }
    stage.addEventListener(
      'wheel',
      (e) => {
        if (e.ctrlKey || e.metaKey || !e.deltaY) return;
        e.preventDefault();
        const p = local(e);
        const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? height : 1);
        zoom(Math.exp(-Math.max(-165, Math.min(165, delta)) * 0.00105), p.x, p.y);
      },
      { passive: false },
    );
    stage.addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const delta = {
        ArrowRight: [-70, 0],
        ArrowLeft: [70, 0],
        ArrowDown: [0, -70],
        ArrowUp: [0, 70],
      }[e.key];
      if (delta) pan(...delta);
      else if (e.key === '+' || e.key === '=') zoom(1.15);
      else if (e.key === '-') zoom(1 / 1.15);
      else if (e.key === 'Home') fit();
      else if (e.key === 'Escape') {
        highlight(null);
        stage.focus();
      } else return;
      e.preventDefault();
    });
    stage.addEventListener('pointerdown', (e) => {
      const link = e.target.closest('a,button');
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
    function highlight(item) {
      if (item?.record === hovered?.record && item?.edge === hovered?.edge) return;
      hovered = item;
      preview(item);
      schedule();
    }
    stage.addEventListener('pointerleave', () => highlight(null));
    stage.addEventListener('focusin', (e) => {
      if (e.target.dataset.edge || e.target.matches(':focus-visible')) highlight(e.target.dataset);
    });
    stage.addEventListener('focusout', () => highlight(null));
    stage.addEventListener('pointermove', (e) => {
      const old = pointers.get(e.pointerId);
      if (!old) {
        if (!pointers.size && e.pointerType === 'mouse') {
          const item = e.target.closest('a,button')?.dataset || at(local(e));
          stage.style.cursor = item ? 'pointer' : '';
          highlight(item);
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
      snapshot: () => ({ camera: { ...target }, layout }),
      fit() {
        target = { ...home };
        layout = aim = null;
        move();
      },
      select(id) {
        inspected = id;
        schedule();
      },
      stop() {
        clearTimeout(pendingMove);
        cancelAnimationFrame(frame);
        observer.disconnect();
      },
    };
  }
  return { create };
})();
