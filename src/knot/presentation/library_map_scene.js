/* One camera for overview, selected records and live neighbourhood detail. */
const LibraryMapScene = (() => {
  const { element, button } = LibraryDOM;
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
      selection,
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
    const legend = stage.nextElementSibling;
    const focus =
      selection &&
      LibraryMapFocus.create(legend, selection, base.points, filtered.adjacent, updateFocus);
    // A hidden mark must not eat a click, catch the wheel or start a drag.
    const pickable = () => (focus?.current.only ? focus.current.nearby : base.points);
    let points = pickable();
    /** @type {Map<string,number>} */
    const neighbours = new Map();
    for (const e of filtered.adjacent.get(selected) || []) {
      const other = e.from === selected ? e.to : e.from;
      if (!neighbours.has(other) || !e.navigation) neighbours.set(other, e.navigation ? 1 : 0);
    }

    const { labels, verbs, sizes, positionLabel, verbFor, measure, verbSize, position, retire } =
      LibraryMapLabels.create(stage, tree, selected, follow, inspect);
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
      layout = saved?.layout,
      beforeFocus = saved?.beforeFocus;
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
    /** @type {ReturnType<typeof setTimeout>} */
    let hold;
    const zoomIn = button('+', () => zoom(1.15));
    const zoomOut = button('−', () => zoom(1 / 1.15));
    zoomIn.setAttribute('aria-label', 'Zoom in');
    zoomOut.setAttribute('aria-label', 'Zoom out');
    const counts = element('span', undefined, 'map-count');
    tools.replaceChildren(zoomOut, counts, zoomIn);
    const grouped = element('span', undefined, 'map-grouped');
    if (!focus) legend.append(grouped);
    else
      stage.setAttribute(
        'aria-description',
        'Activate the current record again to isolate its neighbours. Shift+Enter adds or removes another record. Escape steps back.',
      );
    base.attach(stage, palette, schedule);
    live?.attach(stage, schedule);
    function frameFocus() {
      if (focus?.current.only) {
        beforeFocus ??= { camera: { ...target }, layout };
        target = LibraryMapFocus.frame(points, beforeFocus.camera.radius, minimum, maximum);
        layout = null;
      } else if (beforeFocus) {
        target = { ...beforeFocus.camera };
        layout = beforeFocus.layout;
        beforeFocus = null;
      }
    }
    function updateFocus() {
      points = pickable();
      aim = null;
      highlight(null);
      frameFocus();
      direct = false;
      if (reducedMotion.matches) camera = { ...target };
      paint(0);
      schedule();
      moved();
    }
    /** @param {LibraryRoute} destination */
    function follow(destination) {
      if (focus && destination.id === selected && !inspected) {
        focus.toggle();
        LibraryGraphNote.reveal();
      } else navigate(destination);
    }
    function stepBack() {
      if (inspected) inspect(null);
      else if (focus?.current.only) focus.toggle();
      else if (focus) navigate({ view: 'graph' });
    }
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
        (settled || (!easing && scale > 0 && points.size > 24)) &&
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
          neighbourhood: focus?.current,
          neighbours,
          priorities: tree.priorities,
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
        positionLabel(p, hovered?.record === p.id);
      }
      retire(labels, visible);
      return { visible, fading };
    }

    /** @param {Map<string,MapLabel>} visible */
    function drawConnections(visible) {
      const neighbourhood = focus?.current;
      drawnEdges = LibraryMapEdges.curves(
        shown,
        filtered.adjacent,
        selected,
        verbSize,
        viewport,
        neighbourhood,
      );
      /** @type {Set<string>} */
      const named = new Set();
      const traced = hovered?.edge || inspected;
      const active = traced && drawnEdges.find((line) => line.edge.id === traced);
      for (const [id, link] of labels) {
        link.classList.toggle('map-endpoint', active?.edge.from === id || active?.edge.to === id);
        link.classList.toggle('map-dim', !!neighbourhood && !neighbourhood.nearby.has(id));
        const added = id !== selected && !!neighbourhood?.roots.has(id);
        if (added !== link.classList.contains('map-added')) {
          link.classList.toggle('map-added', added);
          if (added) link.setAttribute('aria-describedby', 'map-added-description');
          else link.removeAttribute('aria-describedby');
        }
      }
      base.draw(viewport, drawnEdges, hovered?.record || selected, shown, neighbourhood);
      for (const line of [...drawnEdges].reverse()) {
        const { edge, label, parallel } = line;
        const quiet = neighbourhood && !neighbourhood.includes(edge);
        const hot =
          line === active ||
          (!quiet &&
            !active &&
            hovered?.record &&
            (edge.to === hovered.record || edge.from === hovered.record));
        const alpha =
          Math.min(visible.get(edge.from).opacity, visible.get(edge.to).opacity) *
          (quiet ? 0.09 : 1);
        if (line !== active)
          LibraryMapEdges.paint(ctx, line, palette, hot, active ? alpha * 0.5 : alpha);
        if (label) {
          const el = verbFor(edge, parallel);
          el.classList.toggle('map-hot', !!hot);
          el.setAttribute('aria-pressed', String(edge.id === inspected));
          position(el, label.left, label.top, alpha);
          named.add(edge.id);
        }
      }
      // Keep the traced direction visible through crossings. Its verb and
      // both endpoints stay in place for keyboard and pointer inspection.
      if (active) LibraryMapEdges.paint(ctx, active, palette, true, 1);
      retire(verbs, named);
    }

    function updateCounts() {
      const scale = 1 / camera.radius;
      const message = scale >= 10 ? Math.round(scale) + '×' : Math.round(scale * 100) + '%';
      if (counts.textContent !== message) counts.textContent = message;
      if (focus) focus.inView(!!shown.length);
      else {
        const detail = shown.length
          ? points.size.toLocaleString() +
            (points.size === 1 ? ' record' : ' records') +
            ' · ' +
            shown.length +
            (shown.length === 1 ? ' label' : ' labels')
          : 'No labels in view · Use Overview';
        if (grouped.textContent !== detail) grouped.textContent = detail;
      }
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
      const line = drawnEdges.find(
        (l) =>
          (!focus || focus.current.includes(l.edge)) &&
          ctx.isPointInStroke(l.path, p.x * ratio, p.y * ratio),
      );
      return line ? { edge: line.edge.id } : null;
    }
    /** @param {string} id @param {boolean} add */
    function chooseRecord(id, add) {
      if (add && focus) focus.add(id);
      else follow({ view: 'graph', id });
    }
    /** @param {Point} p @param {boolean} add */
    function choose(p, add) {
      const item = at(p);
      if (item?.record) chooseRecord(item.record, add);
      else if (item?.edge) inspect(item.edge);
      else stepBack();
    }
    stage.addEventListener('click', (e) => {
      const id = actionElement(e)?.dataset.record;
      if (!id || !e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      chooseRecord(id, true);
    });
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
          actionElement(e)?.dataset.record,
        );
        if (live && hovered?.record && aim?.id) highlight({ record: aim.id });
      },
      { passive: false },
    );
    stage.addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const id = actionElement(e)?.dataset.record;
      if (e.key === 'Enter' && e.shiftKey && id) {
        e.preventDefault();
        chooseRecord(id, true);
        return;
      }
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
        const previewing = !!hovered?.edge;
        highlight(null);
        stage.focus({ preventScroll: true });
        if (!previewing || inspected) stepBack();
      } else return;
      e.preventDefault();
    });
    // We dispatch a tap from pointerup. A native follow-up click can land
    // on the newly mounted record and immediately activate it a second time.
    stage.addEventListener('touchstart', (event) => event.preventDefault(), { passive: false });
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
        if (live || (focus && e.pointerType === 'touch')) {
          const point = link ? points.get(link.dataset.record) : viewport.nearest(p.x, p.y, 11);
          if (live && point) grab = { point, x: point.x, y: point.y, start: p };
          if (focus && e.pointerType === 'touch' && point && point.id !== selected) {
            hold = setTimeout(() => {
              release();
              dragDistance = 4;
              focus.add(point.id);
            }, 480);
          }
        }
      } else {
        release();
        dragDistance = 4;
      }
      pointers.set(e.pointerId, p);
      stage.setPointerCapture(e.pointerId);
    });
    // A touch hold is the equivalent of Shift-click. Leave mouse context
    // menus, drags, two-finger gestures and ordinary link activation alone.
    stage.addEventListener('contextmenu', (event) => {
      if (hold) event.preventDefault();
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
        clearHold();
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
    function clearHold() {
      clearTimeout(hold);
      hold = null;
    }
    function release() {
      clearHold();
      if (!grab) return;
      live.release();
      grab = null;
      if (dragDistance > 3) move();
    }
    stage.addEventListener('pointerup', (e) => {
      if (!pointers.delete(e.pointerId)) return;
      if (!pointers.size && dragDistance <= 3) {
        if (grab) chooseRecord(grab.point.id, e.shiftKey);
        else if (touchLink) touchLink.click();
        else choose(local(e), e.shiftKey);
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
    // History has an exact camera. Only frame a new selection or a switch
    // to a layout that was last used with a different isolation setting.
    if (!!focus?.current.only !== !!beforeFocus || (beforeFocus && saved?.id !== selected)) {
      frameFocus();
      camera = { ...target };
    }
    paint(0);
    const observer = new ResizeObserver(schedule);
    observer.observe(stage);
    if (start) schedule();
    return {
      snapshot: () => ({ camera: { ...target }, layout, beforeFocus }),
      relabel() {
        layout = null;
        for (const [id, label] of labels) LibraryMapLabels.describe(label, tree, id);
        preview(hovered);
        schedule();
      },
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
        clearHold();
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
