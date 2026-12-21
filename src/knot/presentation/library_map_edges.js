/* Route each visible relationship independently. A screen-space lane is
   disposable. Its identity, direction and review fields belong to the edge. */
const LibraryMapEdges = (() => {
  /** @typedef {LabelBox & {mark?:boolean}} Obstacle */
  /** @param {LibraryEdge} edge */
  function verb(edge) {
    if (edge.label.includes(' ')) return edge.label;
    return edge.label === 'about'
      ? 'is about'
      : edge.label.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  }

  /**
   * @param {MapLabel[]} shown
   * @param {Map<string, LibraryEdge[]>} adjacent
   * @param {string} selected
   * @param {(edge:LibraryEdge,parallel:boolean)=>LabelSize} measure
   * @param {MapFrame} frame
   * @param {MapNeighbourhood} [neighbourhood]
   */
  function curves(shown, adjacent, selected, measure, frame, neighbourhood) {
    const { width, height, points, project } = frame;
    const visible = new Map(shown.map((p) => [p.id, p]));
    const selection = visible.get(selected)?.box;
    /** @type {Obstacle[]} */
    const boxes = shown.map((p) => p.box);
    // On small maps keep every point available to the pointer. The four
    // pixels of clearance around each obstacle also apply to these marks.
    if (points.size <= 24) {
      for (const point of points.values()) {
        if (visible.has(point.id)) continue;
        const { x, y } = project(point);
        boxes.push({ left: x - 1, right: x + 1, top: y - 1, bottom: y + 1, mark: true });
      }
    }
    /** @type {Map<string,LibraryEdge[]>} */
    const pairs = new Map();
    for (const a of shown) {
      for (const e of adjacent.get(a.id) || []) {
        if (e.from !== a.id || !visible.has(e.to)) continue;
        const key = JSON.stringify([e.from, e.to].sort());
        if (!pairs.has(key)) pairs.set(key, []);
        pairs.get(key).push(e);
      }
    }
    /** @param {LibraryEdge} e */
    const primary = (e) =>
      neighbourhood ? neighbourhood.direct(e) : e.from === selected || e.to === selected;
    /** @param {LibraryEdge[]} pair */
    const score = ([e]) => (e.navigation ? 2 : 0) + (primary(e) ? 0 : neighbourhood ? 4 : 1);
    /** @type {MapLine[]} */
    const lines = [];
    for (const pair of [...pairs.values()].sort((a, b) => score(a) - score(b))) {
      for (const [i, edge] of pair.entries()) {
        if (lines.length === 300) return lines;
        const a = visible.get(edge.from),
          b = visible.get(edge.to);
        const parallel = pair.length > 1;
        const side = (edge.from === pair[0].from ? 1 : -1) * (i % 2 ? -1 : 1);
        const lane = side * (Math.floor(i / 2) + 1);
        const bends = parallel
          ? [42, 66, 90, 118, 146].map((n) => n * lane)
          : [0, 28, -28, 56, -56];
        const avoid = selection && !primary(edge);
        if (avoid && !parallel) bends.push(94, -94, 128, -128);
        const labelNeeded =
          (!neighbourhood || neighbourhood.includes(edge)) &&
          (parallel || !edge.navigation || primary(edge));
        const size = labelNeeded && measure(edge, parallel);
        let line;
        for (const bend of bends) {
          const curve = route(a, b, bend);
          if (avoid && crosses(selection, curve.start, curve.control, curve.tip)) continue;
          const label = size && labelPosition(curve, size, boxes, width, height);
          if (!line || label)
            line = { ...curve, edge, parallel, label, primary: !selected || primary(edge) };
          if (!size) break;
          if (label) {
            boxes.push(label);
            break;
          }
        }
        if (line) lines.push(line);
      }
    }
    return lines;
  }

  // An unrelated arrow disappearing behind the selection looks like it
  // connects to that record. Test the quadratic's bounding box, subdividing
  // only near the selection. If no bend fits, leave that secondary edge to
  // the connections list. Edges to or from the selection always take priority.
  /**
   * @param {LabelBox} box
   * @param {Point} a
   * @param {Point} control
   * @param {Point} b
   * @returns {boolean}
   */
  function crosses(box, a, control, b, depth = 5) {
    if (
      Math.max(a.x, control.x, b.x) < box.left - 5 ||
      Math.min(a.x, control.x, b.x) > box.right + 5 ||
      Math.max(a.y, control.y, b.y) < box.top - 5 ||
      Math.min(a.y, control.y, b.y) > box.bottom + 5
    )
      return false;
    if (!depth) return true;
    /** @param {Point} p @param {Point} q */
    const middle = (p, q) => ({ x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 });
    const left = middle(a, control),
      right = middle(control, b),
      mid = middle(left, right);
    return crosses(box, a, left, mid, depth - 1) || crosses(box, mid, right, b, depth - 1);
  }

  /**
   * @param {MapLabel} a
   * @param {MapLabel} b
   * @param {number} bend
   */
  function route(a, b, bend) {
    const dx = b.x - a.x,
      dy = b.y - a.y,
      length = Math.hypot(dx, dy) || 1;
    const control = {
      x: (a.x + b.x) / 2 - (2 * bend * dy) / length,
      y: (a.y + b.y) / 2 + (2 * bend * dx) / length,
    };
    if (a === b) {
      // Leave two distinct attachment points for a self-link.
      control.x -= 68 + Math.abs(bend);
      control.y -= 96;
    }
    /** @param {MapLabel} p */
    const end = (p) => {
      const angle = Math.atan2(control.y - p.y, control.x - p.x);
      const x = Math.cos(angle),
        y = Math.sin(angle);
      const r = LibraryMapLayout.connectionDistance(p, x, y);
      return { x: p.x + x * r, y: p.y + y * r };
    };
    const start = end(a),
      tip = end(b);
    if (a === b) {
      start.x = a.x - 14;
      start.y = a.y;
      tip.x = b.x;
      tip.y = b.y - 14;
    }
    const path = new Path2D();
    path.moveTo(start.x, start.y);
    path.quadraticCurveTo(control.x, control.y, tip.x, tip.y);
    return { start, control, tip, path };
  }

  /**
   * @param {MapCurve} curve
   * @param {LabelSize} size
   * @param {Obstacle[]} boxes
   * @param {number} width
   * @param {number} height
   */
  function labelPosition({ start, control, tip }, { w, h }, boxes, width, height) {
    if (w > width - 6 || h > height - 6) return null;
    /** @param {keyof Point} key @param {number} t */
    const at = (key, t) =>
      start[key] * (1 - t) ** 2 + control[key] * 2 * t * (1 - t) + tip[key] * t ** 2;
    for (const t of [0.5, 0.36, 0.64, 0.24, 0.76]) {
      const x = at('x', t),
        y = at('y', t);
      if (x < 6 || y < 6 || x > width - 6 || y > height - 6) continue;
      // A curve near the rim can still carry a readable verb. Keep its
      // attachment inside the button while nudging the text into view.
      const left = Math.max(3, Math.min(width - w - 3, x - w / 2)),
        top = Math.max(3, Math.min(height - h - 3, y - h / 2));
      const box = { left, top, right: left + w, bottom: top + h };
      const blocked = boxes.find((other) => LibraryMapLayout.intersects(other, box, 4));
      if (!blocked) return box;
      if (!blocked.mark) continue;
      // Slide past a bare point only while the arrow still passes through
      // the verb. That can save both review states on a narrow screen.
      const shift = y < blocked.top ? blocked.top - 4 - h : blocked.bottom + 4;
      if (shift < 3 || shift + h > height - 3 || shift > y - 3 || shift + h < y + 3) continue;
      const moved = { ...box, top: shift, bottom: shift + h };
      if (!boxes.some((other) => LibraryMapLayout.intersects(other, moved, 4))) return moved;
    }
    return null;
  }

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {MapLine} line
   * @param {MapColors} palette
   * @param {boolean} highlighted
   * @param {number} opacity
   */
  function paint(ctx, line, palette, highlighted, opacity) {
    const { edge, control, tip, path } = line;
    ctx.globalAlpha = opacity * (highlighted ? 1 : line.primary ? 0.84 : 0.39);
    ctx.strokeStyle = ctx.fillStyle = highlighted
      ? palette.accent
      : edge.navigation
        ? palette.navigation
        : palette.edge;
    ctx.lineWidth = highlighted ? 2.5 : line.primary ? 1.5 : 1;
    if (edge.navigation) ctx.setLineDash([5, 5]);
    ctx.stroke(path);
    ctx.setLineDash([]);
    const angle = Math.atan2(tip.y - control.y, tip.x - control.x);
    ctx.beginPath();
    ctx.moveTo(tip.x, tip.y);
    for (const delta of [-0.46, 0.46])
      ctx.lineTo(tip.x - 9 * Math.cos(angle + delta), tip.y - 9 * Math.sin(angle + delta));
    ctx.fill();
  }
  return { verb, curves, paint };
})();
