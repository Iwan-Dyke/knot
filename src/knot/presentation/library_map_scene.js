/* One camera for overview, selected records and live neighbourhood detail. */
const LibraryMapScene = (() => {
  const { element, button, routeLink } = LibraryDOM;
  /**
   * @param {HTMLElement} stage
   * @param {MapTree} tree
   * @param {string} selected
   * @param {Navigate} navigate
   * @param {MapActions['inspect']} inspect
   */
  function createLabels(stage, tree, selected, navigate, inspect) {
    /** @type {Map<string,HTMLAnchorElement>} */
    const labels = new Map();
    /** @type {Map<string,HTMLButtonElement>} */
    const verbs = new Map();
    /** @type {Map<string,LabelSize>} */
    const sizes = new Map();
    /** @param {string} id */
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
    /** @param {LibraryEdge} edge @param {boolean} parallel */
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
    // Append first, then read dimensions together to avoid forcing layout
    // for every new label on a wheel frame. Cache until the width changes.
    /** @param {string[]} ids */
    function measure(ids) {
      const fresh = ids.filter((id) => !sizes.has(id)).map(labelFor);
      for (const el of fresh)
        sizes.set(el.dataset.record, { w: el.offsetWidth, h: el.offsetHeight });
      return sizes;
    }
    /** @param {LibraryEdge} edge @param {boolean} parallel */
    function verbSize(edge, parallel) {
      const key = JSON.stringify([edge.label, !!edge.navigation, parallel && edge.status]);
      if (!sizes.has(key)) {
        const el = verbFor(edge, parallel);
        sizes.set(key, { w: el.offsetWidth, h: el.offsetHeight });
      }
      return sizes.get(key);
    }
    /**
     * @param {HTMLElement} el
     * @param {number} left
     * @param {number} top
     * @param {number} opacity
     */
    function position(el, left, top, opacity) {
      el.style.transform = 'translate(' + Math.round(left) + 'px,' + Math.round(top) + 'px)';
      el.style.opacity = String(opacity);
    }
    /**
     * @param {Map<string,HTMLElement>} elements
     * @param {{has(id:string):boolean}} wanted
     */
    function retire(elements, wanted) {
      for (const [id, el] of elements) {
        if (wanted.has(id)) continue;
        if (el === document.activeElement) stage.focus({ preventScroll: true });
        el.remove();
        elements.delete(id);
      }
    }

    return { labels, verbs, sizes, labelFor, verbFor, measure, verbSize, position, retire };
  }

  /**
   * @param {HTMLElement} stage
   * @param {HTMLElement} tools
   * @param {SceneOptions} options
   */
  function create(
    stage,
    tools,
    {
      base,
      live,
      tree,
      filtered,
      region,
      selected,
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
    const canvas = element('canvas', undefined, 'map-detail');
    canvas.setAttribute('aria-hidden', 'true');
    stage.append(canvas);
    const ctx = canvas.getContext('2d'),
      colors = getComputedStyle(stage);
    /** @param {string} name */
    const color = (name) => colors.getPropertyValue('--' + name).trim();
    const palette = {
      node: color('entity'),
      note: color('navigation'),
      edge: color('muted'),
      navigation: color('navigation'),
      accent: color('accent'),
    };
    const points = base.points;
    /** @type {Map<string,number>} */
    const neighbours = new Map();
    for (const e of filtered.adjacent.get(selected) || []) {
      const other = e.from === selected ? e.to : e.from;
      if (!neighbours.has(other) || !e.navigation) neighbours.set(other, e.navigation ? 1 : 0);
    }

    const { labels, verbs, sizes, labelFor, verbFor, measure, verbSize, position, retire } =
      createLabels(stage, tree, selected, navigate, inspect);
    /** @type {MapFrame} */
    let viewport;
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const minimum = Math.min(0.12, 0.6 / Math.sqrt(tree.positions.size));
    const home = () => live?.home() || { x: 0, y: 0, radius: 1 };
    const maximum = live ? 4 : 1.6;
    // New selections share the fitted map. Following a mark on the map
    // carries the exact camera, including a zoom or pan already in progress.
    const goal =
      saved?.camera ||
      (region.key === 'all' ? home() : { x: region.x, y: region.y, radius: region.radius });

    let target = { ...goal },
      camera = { ...(reducedMotion.matches ? goal : start || goal) },
      lastFrame = 0,
      direct = false,
      firstPaint = true,
      layout = saved?.layout;
    /** @type {number | null} */
    let frame = null;
    /** @type {MapItem | null} */
    let hovered = null;
    /** @type {MapAim} */
    let aim;
    /** @type {MapLabel[]} */
    let shown = [];
    /** @type {MapLine[]} */
    let drawnEdges = [];
    let width = 0,
      height = 0;
    /** @type {Map<number,Point>} */
    const pointers = new Map();
    let dragDistance = 0;
    /** @type {Point & {point:MapMark; start:Point}} */
    let grab;
    /** @type {HTMLElement} */
    let touchLink = null;
    const zoomIn = button('+', () => zoom(1.15));
    const zoomOut = button('−', () => zoom(1 / 1.15));
    zoomIn.setAttribute('aria-label', 'Zoom in');
    zoomOut.setAttribute('aria-label', 'Zoom out');
    const counts = element('span', undefined, 'map-count');
    tools.replaceChildren(zoomOut, counts, zoomIn);
    const grouped = element('span', undefined, 'map-grouped');
    stage.nextElementSibling.append(grouped);
    base.attach(stage, palette, schedule);
    live?.attach(stage, schedule);
    // Input updates a destination. One animation callback samples all input
    // received since the last display frame, including translation and pinch.
    function schedule() {
      if (frame === null) frame = requestAnimationFrame(tick);
    }
    /** @param {number} now */
    function tick(now) {
      frame = null;
      // Keep the aimed record under the wheel as its neighbours settle.
      // Pan, pinch, drag and Home all release this point of reference.
      const anchor = live && target.radius < 1 && !pointers.size && points.get(aim?.id);
      const x = anchor?.x,
        y = anchor?.y;
      const settled = live?.tick(now);
      if (anchor) {
        camera.x += anchor.x - x;
        camera.y += anchor.y - y;
        target.x += anchor.x - x;
        target.y += anchor.y - y;
      }
      const dt = lastFrame ? Math.min(64, now - lastFrame) : 16;
      lastFrame = now;
      const distance = Math.hypot(target.x - camera.x, target.y - camera.y) / target.radius;
      const scale = Math.log(target.radius / camera.radius);
      const easing =
        !direct && !reducedMotion.matches && (distance > 0.0005 || Math.abs(scale) > 0.0005);
      // Reconsider names once the groups settle or Overview finishes
      // zooming out. Keep any active pointer or keyboard target in place.
      const refreshNames =
        live &&
        (settled || (!easing && scale > 0)) &&
        points.size > 24 &&
        target.radius >= 1 &&
        !aim &&
        !hovered &&
        !pointers.size &&
        !stage.querySelector('a:focus, button:focus');
      if (refreshNames) layout = null;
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
      if (settled || refreshNames) moved();
      if (easing || fading) schedule();
      else lastFrame = 0;
    }
    // Save the last target for Forward without cloning the graph on every frame.
    /** @type {ReturnType<typeof setTimeout>} */
    let pendingMove;
    function move() {
      schedule();
      clearTimeout(pendingMove);
      pendingMove = setTimeout(moved, 120);
    }
    /**
     * @param {number} factor
     * @param {number} [x]
     * @param {number} [y]
     * @param {string} [record]
     */
    function zoom(factor, x, y, record) {
      const anchor =
        x == null ? points.get(selected) : points.get(record) || viewport.nearest(x, y, 9);
      // Labels stay the same size on screen. Scale around their mark, or
      // each notch multiplies the distance between the pointer and the mark.
      // A pinch still follows the moving midpoint of the two fingers.
      if (anchor && pointers.size < 2) {
        const fixed = viewport.project(anchor);
        if (fixed.x >= 0 && fixed.x <= width && fixed.y >= 0 && fixed.y <= height) {
          x = fixed.x;
          y = fixed.y;
        }
      }
      x ??= width / 2;
      y ??= height / 2;
      aim = { x, y, id: live && pointers.size >= 2 ? undefined : anchor?.id };
      const radius = Math.max(minimum, Math.min(maximum, target.radius / factor));
      target.x += ((x - width / 2) * (target.radius - radius)) / (viewport.sx * camera.radius);
      target.y += ((y - height / 2) * (target.radius - radius)) / (viewport.sy * camera.radius);
      target.radius = radius;
      move();
    }
    /** @param {number} dx @param {number} dy */
    function pan(dx, dy) {
      target.x -= (dx * target.radius) / (viewport.sx * camera.radius);
      target.y -= (dy * target.radius) / (viewport.sy * camera.radius);
      aim = null;
      move();
    }
    /** @param {number} dt */
    function placeLabels(dt) {
      const placement = LibraryMapLayout.place(
        viewport,
        {
          selected,
          neighbours,
          connections: live && filtered.adjacent,
          measure,
          aim,
          hovered: grab?.point.id || hovered?.record,
        },
        layout,
      );
      layout = placement.saved;
      const opacity = new Map(shown.map((p) => [p.id, p.opacity]));
      /** @type {Map<string,MapLabel>} */
      const visible = new Map();
      shown = placement.shown;
      const step = firstPaint || reducedMotion.matches ? 1 : dt / 125;
      firstPaint = false;
      let fading = false;
      for (const p of shown) {
        visible.set(p.id, p);
        p.opacity = Math.min(1, (opacity.get(p.id) || 0) + step);
        if (p.opacity < 1) fading = true;
        const label = labelFor(p.id);
        position(label, p.left, p.top, p.opacity);
      }
      retire(labels, visible);
      return { visible, fading };
    }

    /** @param {Map<string,MapLabel>} visible */
    function drawConnections(visible) {
      drawnEdges = LibraryMapEdges.curves(
        shown,
        filtered.adjacent,
        selected,
        verbSize,
        width,
        height,
      );
      /** @type {Set<string>} */
      const named = new Set();
      base.draw(viewport, drawnEdges, hovered?.record || selected, shown);
      for (const line of [...drawnEdges].reverse()) {
        const { edge, label, parallel } = line;
        const hot =
          edge.id === inspected ||
          edge.id === hovered?.edge ||
          (hovered?.record && (edge.to === hovered.record || edge.from === hovered.record));
        const alpha = Math.min(visible.get(edge.from).opacity, visible.get(edge.to).opacity);
        LibraryMapEdges.paint(ctx, line, palette, hot, alpha);
        if (label) {
          const el = verbFor(edge, parallel);
          el.classList.toggle('map-hot', !!hot);
          el.setAttribute('aria-pressed', String(edge.id === inspected));
          position(el, label.left, label.top, alpha);
          named.add(edge.id);
        }
      }
      retire(verbs, named);
    }

    function drawMarkers() {
      for (const p of shown) {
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
      ctx.globalAlpha = 1;
    }

    function updateCounts() {
      const scale = 1 / camera.radius;
      const message = scale >= 10 ? Math.round(scale) + '×' : Math.round(scale * 100) + '%';
      if (counts.textContent !== message) counts.textContent = message;
      const detail = shown.length
        ? points.size.toLocaleString() +
          (points.size === 1 ? ' record' : ' records') +
          ' · ' +
          shown.length +
          (shown.length === 1 ? ' label' : ' labels')
        : 'No labels in view · Use Overview';
      if (grouped.textContent !== detail) grouped.textContent = detail;
      zoomIn.disabled = camera.radius <= minimum;
      zoomOut.disabled = camera.radius >= maximum;
      onFrame(
        shown.map((p) => tree.byId.get(p.id)),
        drawnEdges.map((l) => l.edge),
      );
    }

    /** @param {number} dt */
    function paint(dt) {
      if (width !== stage.clientWidth) sizes.clear();
      width = stage.clientWidth;
      height = stage.clientHeight;
      if (!width || !height) return false;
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
      viewport = LibraryMapLayout.view(width, height, camera, tree, points, !!live);

      const { visible, fading } = placeLabels(dt);
      drawConnections(visible);
      drawMarkers();
      updateCounts();
      return fading;
    }

    /** @param {Event} event */
    function targetElement(event) {
      return /** @type {HTMLElement} */ (event.target);
    }
    /** @param {Event} event */
    function actionElement(event) {
      return /** @type {HTMLElement | null} */ (targetElement(event).closest('a,button'));
    }
    /** @param {MouseEvent} e */
    function local(e) {
      const r = stage.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    }
    /** @param {Point} p */
    function at(p) {
      const node = viewport.nearest(p.x, p.y, 11);
      if (node) return { record: node.id };
      const ratio = devicePixelRatio || 1;
      ctx.lineWidth = 10;
      const line = drawnEdges.find((l) => ctx.isPointInStroke(l.path, p.x * ratio, p.y * ratio));
      return line ? { edge: line.edge.id } : null;
    }
    /** @param {Point} p */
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
        zoom(
          Math.exp(-Math.max(-165, Math.min(165, delta)) * 0.00105),
          p.x,
          p.y,
          targetElement(e).dataset.record,
        );
        if (live && hovered?.record && aim?.id) highlight({ record: aim.id });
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
      if (delta) pan(delta[0], delta[1]);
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
      const link = actionElement(e);
      const movable = live && link?.dataset.record && !e.ctrlKey && !e.metaKey && !e.shiftKey;
      if (e.button !== 0 || (link && e.pointerType !== 'touch' && !movable)) return;
      const p = local(e);
      if (!pointers.size) {
        target = { ...camera };
        direct = true;
        dragDistance = 0;
        touchLink = link;
        if (live) {
          const point = link ? points.get(link.dataset.record) : viewport.nearest(p.x, p.y, 11);
          if (point) grab = { point, x: point.x, y: point.y, start: p };
        }
      } else {
        release();
        dragDistance = 4;
      }
      pointers.set(e.pointerId, p);
      stage.setPointerCapture(e.pointerId);
    });
    /** @param {MapItem | null} item */
    function highlight(item) {
      if (item?.record === hovered?.record && item?.edge === hovered?.edge) return;
      hovered = item;
      preview(item);
      schedule();
    }
    stage.addEventListener('pointerleave', () => highlight(null));
    stage.addEventListener('focusin', (e) => {
      const target = targetElement(e);
      if (target.dataset.edge || target.matches(':focus-visible')) highlight(target.dataset);
    });
    stage.addEventListener('focusout', () => highlight(null));
    stage.addEventListener('pointermove', (e) => {
      const old = pointers.get(e.pointerId);
      if (!old) {
        if (!pointers.size && e.pointerType === 'mouse') {
          const item = actionElement(e)?.dataset || at(local(e));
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
      } else if (dragDistance > 3) {
        if (grab) {
          aim = null;
          live.drag(
            grab.point,
            grab.x + (p.x - grab.start.x) / viewport.sx,
            grab.y + (p.y - grab.start.y) / viewport.sy,
          );
        } else pan(dx, dy);
      }
    });
    function release() {
      if (!grab) return;
      live.release();
      grab = null;
      if (dragDistance > 3) move();
    }
    stage.addEventListener('pointerup', (e) => {
      if (!pointers.delete(e.pointerId)) return;
      if (!pointers.size && dragDistance <= 3) {
        if (grab) navigate({ view: 'graph', id: grab.point.id });
        else if (touchLink) touchLink.click();
        else choose(local(e));
        direct = false;
      }
      release();
    });
    /** @param {PointerEvent} e */
    function cancel(e) {
      if (pointers.delete(e.pointerId)) release();
    }
    stage.addEventListener('pointercancel', cancel);
    stage.addEventListener('lostpointercapture', cancel);
    paint(0);
    const observer = new ResizeObserver(schedule);
    observer.observe(stage);
    if (start) schedule();
    return {
      snapshot: () => ({ camera: { ...target }, layout }),
      /** @param {string} id */
      contains(id) {
        if (!viewport || !points.has(id)) return false;
        const { x, y } = viewport.project(points.get(id));
        return x >= 11 && x <= width - 11 && y >= 11 && y <= height - 11;
      },
      fit() {
        target = home();
        layout = aim = null;
        move();
      },
      /** @param {string} id */
      select(id) {
        inspected = id;
        schedule();
      },
      stop() {
        live?.release();
        clearTimeout(pendingMove);
        cancelAnimationFrame(frame);
        observer.disconnect();
        base.detach();
      },
    };
  }
  return { create };
})();
