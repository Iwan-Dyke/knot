/* Both maps share one WebGL context. The fixed map changes only camera
   uniforms on zoom. Live network streams moving marks and visible lines. */
const LibraryMapBase = (() => {
  const liveLimit = 1400;
  const localLimit = 900;

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {MapDrawing} frame
   * @param {MapSegment[]} lines
   * @param {MapColors} palette
   */
  function drawCanvas(ctx, frame, lines, palette) {
    const { width, height, camera, sx, sy, ratio, indices, focus, focusInk, ink, size, points } =
      frame;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    /** @param {Point} p */
    const x = (p) => width / 2 + (p.x - camera.x) * sx;
    /** @param {Point} p */
    const y = (p) => height / 2 + (p.y - camera.y) * sy;
    for (const i of indices) {
      const { a, b, edge } = lines[i];
      const ax = x(a),
        ay = y(a),
        bx = x(b),
        by = y(b);
      if (
        Math.max(ax, bx) < 0 ||
        Math.min(ax, bx) > width ||
        Math.max(ay, by) < 0 ||
        Math.min(ay, by) > height
      )
        continue;
      const hot = a.index === focus || b.index === focus;
      ctx.globalAlpha = hot ? focusInk : ink;
      ctx.strokeStyle = hot ? palette.accent : edge.navigation ? palette.note : palette.edge;
      if (edge.navigation) ctx.setLineDash([5, 5]);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(bx, by);
      ctx.stroke();
      if (edge.navigation) ctx.setLineDash([]);
    }
    if (frame.contextInk) marks(points, frame.contextInk, size);
    if (frame.neighbourhood) marks(frame.neighbourhood.nearby, 1, frame.nearbySize);
    /** @param {MapPoints} records @param {number} opacity @param {number} size */
    function marks(records, opacity, size) {
      ctx.globalAlpha = Math.min(1, size / 3) * opacity;
      // Bound the cost of path filling on software canvases.
      for (const note of [true, false]) {
        ctx.fillStyle = note ? palette.note : palette.node;
        let count = 0;
        ctx.beginPath();
        for (const p of records.values()) {
          if (p.note !== note) continue;
          const px = x(p),
            py = y(p),
            r = (size + p.weight * Math.min(size * 0.15, 1)) / 2;
          if (px < -r || px > width + r || py < -r || py > height + r) continue;
          if (note) ctx.fillRect(px - r, py - r, 2 * r, 2 * r);
          else {
            ctx.moveTo(px + r, py);
            ctx.arc(px, py, r, 0, Math.PI * 2);
            if (++count % 256 === 0) {
              ctx.fill();
              ctx.beginPath();
            }
          }
        }
        if (count % 256) ctx.fill();
      }
    }
  }

  function create() {
    /** @type {HTMLCanvasElement} */
    let canvas;
    /** @type {ReturnType<typeof LibraryMapGL.create>} */
    let gpu;
    /** @type {CanvasRenderingContext2D} */
    let ctx;
    /** @type {HTMLElement} */
    let stage;
    /** @type {()=>void} */
    let redraw;
    /** @type {MapColors} */
    let palette;
    /** @type {MapPoints} */
    let points;
    /** @type {Map<string,LibraryEdge>} */
    let edges;
    /** @type {MapSegment[]} */
    let lines;
    /** @type {Map<string,number>} */
    let ordinals;
    /** @type {LibraryNode[]} */
    let lastNodes;
    /** @type {LibraryEdge[]} */
    let lastConnections;
    /** @type {string} */
    let extra;
    /** @type {Density} */
    let raster;
    /** @type {HTMLCanvasElement} */
    let background;
    /** @type {Map<string,LibraryEdge[]>} */
    let adjacent;
    /** @type {boolean} */
    let live;
    /** @type {boolean} */
    let dirty;
    /** @param {Density} raster */
    function backdrop({ width, height, pixels }) {
      const surface = document.createElement('canvas');
      surface.width = width;
      surface.height = height;
      surface.setAttribute('aria-hidden', 'true');
      surface.className = 'map-density';
      const ctx = surface.getContext('2d');
      const image = ctx.createImageData(width, height);
      for (let i = 0; i < pixels.length; i++)
        image.data[i * 4 + 3] = Math.min(85, 14 * Math.log1p(pixels[i]));
      ctx.putImageData(image, 0, 0);
      ctx.globalCompositeOperation = 'source-in';
      ctx.fillStyle = palette.edge;
      ctx.fillRect(0, 0, width, height);
      return surface;
    }
    /** @param {boolean} allowGPU @returns {void} */
    function surface(allowGPU) {
      canvas = document.createElement('canvas');
      canvas.className = 'map-base';
      canvas.setAttribute('aria-hidden', 'true');
      if (allowGPU) {
        try {
          gpu = LibraryMapGL.create(canvas, liveLimit);
        } catch {
          gpu = null;
        }
        if (!gpu) return surface(false);
        canvas.addEventListener(
          'webglcontextlost',
          () => {
            canvas.remove();
            gpu = null;
            surface(false);
            if (stage) {
              attach(stage, palette, redraw);
              redraw();
            }
          },
          { once: true },
        );
      } else ctx = canvas.getContext('2d');
    }
    /**
     * @param {HTMLElement} parent
     * @param {MapColors} colors
     * @param {()=>void} schedule
     */
    function attach(parent, colors, schedule) {
      if (!canvas) surface(true);
      stage = parent;
      redraw = schedule;
      palette = colors;
      stage.dataset.renderer = gpu ? 'webgl' : 'canvas';
      stage.prepend(canvas);
      if (dirty) {
        gpu?.load(points, lines, palette, live);
        background = raster && backdrop(raster);
      }
      if (background) stage.prepend(background);
      dirty = false;
    }
    /**
     * @param {MapTree} tree
     * @param {EligibleGraph} filtered
     * @param {string} selected
     * @param {boolean} moving
     */
    function prepare(tree, filtered, selected, moving) {
      const keep = selected && !filtered.nodes.some((n) => n.id === selected) ? selected : null;
      if (
        lastNodes === filtered.nodes &&
        lastConnections === filtered.connections &&
        extra === keep &&
        live === moving
      )
        return edges;
      lastNodes = filtered.nodes;
      lastConnections = filtered.connections;
      extra = keep;
      live = moving;
      points = new Map();
      const include = new Set(filtered.nodes.map((n) => n.id));
      if (keep) include.add(keep);
      tree.regions.get('all').ids.forEach((id, rank) => {
        if (!include.has(id)) return;
        const degree = filtered.adjacent.get(id)?.length || 0;
        points.set(id, {
          id,
          rank,
          index: points.size,
          ...tree.positions.get(id),
          weight: Math.min(3, Math.log2(1 + degree) * 0.5),
          note: tree.byId.get(id).role === 'note',
        });
      });
      adjacent = filtered.adjacent;
      raster = live
        ? null
        : filtered.connections.length === tree.edgeCount
          ? tree.density
          : LibraryMapModel.density(tree.positions, filtered.connections);
      edges = new Map();
      ordinals = new Map();
      lines = filtered.connections.map((edge, i) => {
        edges.set(edge.id, edge);
        ordinals.set(edge.id, i);
        return { a: points.get(edge.from), b: points.get(edge.to), edge };
      });
      dirty = true;
      return edges;
    }
    // Zoom reveals local lines. At overview scale the raster
    // already contains every edge, so trace only the named neighbourhoods.
    // Never repeat a straight chord behind an individually routed arrow.
    /**
     * @param {MapFrame} frame
     * @param {MapLine[]} overlay
     * @param {string} current
     * @param {MapLabel[]} shown
     * @param {MapNeighbourhood} [neighbourhood]
     */
    function lineIndices(frame, overlay, current, shown, neighbourhood) {
      const skip = new Set(overlay.map((l) => l.edge.id));
      /** @param {LibraryEdge} edge */
      const wanted = (edge) =>
        !skip.has(edge.id) && (!neighbourhood || neighbourhood.includes(edge));
      if (!background && (!live || lines.length <= liveLimit)) {
        const all = [];
        for (let i = 0; i < lines.length; i++) if (wanted(lines[i].edge)) all.push(i);
        return all;
      }
      const { sx, sy, camera, scale, width, height } = frame;
      if (background) {
        background.style.transform =
          'translate(' + -camera.x * sx + 'px,' + -camera.y * sy + 'px) scale(' + scale + ')';
        background.style.opacity = String(
          neighbourhood ? 0 : Math.max(0, Math.min(1, 1.4 * camera.radius - 0.24)),
        );
      }
      /** @type {number[]} */
      const indices = [];
      /** @param {{id:string}} p */
      function trace(p) {
        if (!p) return;
        for (const edge of adjacent.get(p.id) || []) {
          if (!wanted(edge)) continue;
          const i = ordinals.get(edge.id);
          const { a, b } = lines[i];
          if (indices.length >= localLimit) break;
          if (p.id !== current && !neighbourhood?.roots.has(p.id)) {
            if (Math.abs(a.x - b.x) * sx > width * 0.55 || Math.abs(a.y - b.y) * sy > height * 0.55)
              continue;
          }
          indices.push(i);
          skip.add(edge.id);
        }
      }
      if (neighbourhood) for (const id of neighbourhood.roots) trace(points.get(id));
      trace(points.get(current));
      for (const p of shown) trace(p);
      const localBudget = live
        ? localLimit
        : Math.min(localLimit, Math.round((1 - camera.radius) * 1100));
      if (indices.length < localBudget)
        frame.candidates((p) => {
          if (indices.length >= localBudget) return true;
          const { x, y } = frame.project(p);
          if (x < 0 || y < 0 || x > width || y > height) return false;
          trace(p);
          return true;
        });
      // A fixed density image would imply links to old positions. Fill the
      // overview with an evenly spaced sample of actual, moving connections.
      if (live && camera.radius > 0.25 && !neighbourhood) {
        // Keep the same sample across frames even when named records change.
        const stride = Math.ceil(lines.length / (liveLimit - localLimit));
        for (let i = 0; i < lines.length; i += stride)
          if (!skip.has(lines[i].edge.id)) indices.push(i);
      }
      return indices;
    }
    /**
     * @param {MapFrame} frame
     * @param {MapLine[]} overlay
     * @param {string} current
     * @param {MapLabel[]} shown
     * @param {MapNeighbourhood} [neighbourhood]
     */
    function draw(frame, overlay, current, shown, neighbourhood) {
      const { width, height, camera } = frame;
      const ratio = devicePixelRatio || 1;
      if (
        canvas.width !== Math.round(width * ratio) ||
        canvas.height !== Math.round(height * ratio)
      ) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      // Scale marks more slowly than the distance between them. In crowded
      // regions small translucent points convey density without hiding lines.
      const spacing = Math.sqrt((width * height) / points.size) / camera.radius;
      const size = Math.max(1, Math.min(9, Math.sqrt(spacing) * 0.7));
      const indices = lineIndices(frame, overlay, current, shown, neighbourhood);
      const ink = Math.min(0.31, 1.6 / Math.sqrt(Math.max(1, indices.length)));
      const focus = points.get(current)?.index ?? -1;
      const focusInk = Math.min(0.56, 1.8 / Math.sqrt(adjacent.get(current)?.length || 1));

      const contextInk = !neighbourhood ? 1 : neighbourhood.only ? 0 : 0.1;
      const drawing = {
        ...frame,
        ratio,
        size,
        nearbySize: Math.max(3.5, size),
        ink,
        indices,
        focus,
        focusInk,
        neighbourhood,
        contextInk,
      };
      if (gpu) gpu.draw(drawing);
      else drawCanvas(ctx, drawing, lines, palette);
    }
    return {
      prepare,
      attach,
      draw,
      detach() {
        stage = redraw = null;
      },
      get points() {
        return points;
      },
      get sampled() {
        return live && lines.length > liveLimit;
      },
    };
  }
  return { create };
})();
