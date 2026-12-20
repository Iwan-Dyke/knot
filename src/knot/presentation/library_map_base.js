/* Both maps share one WebGL context. The fixed map changes only camera
   uniforms on zoom. Live network streams moving marks and visible lines. */
const LibraryMapBase = (() => {
  const liveLimit = 1400;
  const localLimit = 900;
  const vertex = `
    attribute vec2 position;
    attribute vec2 endpoints;
    attribute vec2 run;
    attribute float kind, weight;
    uniform vec2 centre, pixels;
    uniform float scale, size, focus, ratio;
    varying float shape, distancePx, emphasis;
    void main() {
      vec2 p = (position - centre) * scale;
      gl_Position = vec4(p.x, -p.y, 0., 1.);
      gl_PointSize = (size + weight * min(size * .15, 1.)) * ratio;
      shape = kind;
      distancePx = length(run * pixels);
      emphasis = (focus == endpoints.x || focus == endpoints.y) ? 1. : 0.;
    }
  `;
  const fragment = `
    precision highp float;
    uniform vec4 entity, note, edge, accent;
    uniform float ink, focusInk, size;
    varying float shape, distancePx, emphasis;
    void main() {
      if (shape < 1.5) {
        float opacity = 1.;
        if (shape < 0.5) {
          opacity = 1. - smoothstep(.36, .5, length(gl_PointCoord - .5));
        }
        vec4 color = shape < .5 ? entity : note;
        gl_FragColor = vec4(color.rgb, color.a * opacity * min(size / 3., 1.));
      } else {
        bool navigation = shape > 2.5;
        if (navigation && mod(distancePx, 10.) > 5.) discard;
        vec4 color = mix(navigation ? note : edge, accent, emphasis * .48);
        gl_FragColor = vec4(color.rgb, color.a * mix(ink, focusInk, emphasis));
      }
    }
  `;
  function webgl(canvas) {
    const options = { depth: false, antialias: false };
    const gl = canvas.getContext('webgl2', options) || canvas.getContext('webgl', options);
    if (!gl || (!gl.drawBuffers && !gl.getExtension('OES_element_index_uint'))) return null;
    const program = gl.createProgram();
    function compile(type, source) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    compile(gl.VERTEX_SHADER, vertex);
    compile(gl.FRAGMENT_SHADER, fragment);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program);
      return null;
    }
    gl.useProgram(program);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const uniforms = {};
    for (const name of [
      'centre',
      'pixels',
      'scale',
      'size',
      'focus',
      'ratio',
      'entity',
      'note',
      'edge',
      'accent',
      'ink',
      'focusInk',
    ])
      uniforms[name] = gl.getUniformLocation(program, name);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    let offset = 0;
    for (const [name, count] of [
      ['position', 2],
      ['endpoints', 2],
      ['run', 2],
      ['kind', 1],
      ['weight', 1],
    ]) {
      const location = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, count, gl.FLOAT, false, 32, offset);
      offset += count * 4;
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    let pointCount, lineCount, order, stream;
    return {
      load(points, lines, palette, live) {
        pointCount = points.size;
        lineCount = live ? Math.min(liveLimit, lines.length) : lines.length;
        const data = new Float32Array((pointCount + lineCount * 2) * 8);
        let i = 0;
        function add(p, a, b, dx, dy, kind, weight) {
          data[i++] = p.x;
          data[i++] = p.y;
          data[i++] = a.index;
          data[i++] = b.index;
          data[i++] = dx;
          data[i++] = dy;
          data[i++] = kind;
          data[i++] = weight;
        }
        function line({ a, b, edge }) {
          const kind = edge.navigation ? 3 : 2;
          add(a, a, b, 0, 0, kind, 0);
          add(b, a, b, b.x - a.x, b.y - a.y, kind, 0);
        }
        if (live) i = lineCount * 16;
        else for (const link of lines) line(link);
        for (const p of points.values()) add(p, p, p, 0, 0, p.note ? 1 : 0, p.weight);
        gl.bufferData(gl.ARRAY_BUFFER, data, live ? gl.DYNAMIC_DRAW : gl.STATIC_DRAW);
        stream = live
          ? (indices) => {
              i = 0;
              for (const index of indices) line(lines[index]);
              for (const p of points.values()) {
                const offset = (lineCount * 2 + p.index) * 8;
                data[offset] = p.x;
                data[offset + 1] = p.y;
              }
              gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
              if (indices.length) gl.drawArrays(gl.LINES, 0, indices.length * 2);
            }
          : null;
        for (const [uniform, css] of [
          ['entity', 'node'],
          ['note', 'note'],
          ['edge', 'edge'],
          ['accent', 'accent'],
        ]) {
          // The theme validator accepts RGB and RGBA in short or long hex.
          const hex = palette[css].slice(1);
          const rgba = (hex.length < 5 ? hex.replace(/./g, '$&$&') : hex).padEnd(8, 'f');
          gl.uniform4fv(
            uniforms[uniform],
            rgba.match(/../g).map((c) => parseInt(c, 16) / 255),
          );
        }
        order = new Uint32Array(live ? 0 : lines.length * 2);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, order.byteLength, gl.DYNAMIC_DRAW);
      },
      draw({ camera, sx, sy, scale, size, ink, ratio, focus, focusInk, indices }) {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform2f(uniforms.centre, camera.x, camera.y);
        gl.uniform2f(uniforms.pixels, sx, sy);
        gl.uniform1f(uniforms.scale, scale);
        gl.uniform1f(uniforms.size, size);
        gl.uniform1f(uniforms.ink, ink);
        gl.uniform1f(uniforms.focusInk, focusInk);
        gl.uniform1f(uniforms.ratio, ratio);
        gl.uniform1f(uniforms.focus, focus);
        if (stream) stream(indices);
        else if (indices.length) {
          let n = 0;
          for (const i of indices) {
            order[n++] = 2 * i;
            order[n++] = 2 * i + 1;
          }
          gl.bufferSubData(gl.ELEMENT_ARRAY_BUFFER, 0, order.subarray(0, n));
          gl.drawElements(gl.LINES, n, gl.UNSIGNED_INT, 0);
        }
        gl.drawArrays(gl.POINTS, lineCount * 2, pointCount);
      },
    };
  }
  function create() {
    let canvas, gpu, ctx, stage, redraw, palette, points, edges, lines, ordinals;
    let lastNodes, lastConnections, extra, dirty, raster, background, adjacent, live;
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
    function surface(allowGPU) {
      canvas = document.createElement('canvas');
      canvas.className = 'map-base';
      canvas.setAttribute('aria-hidden', 'true');
      if (allowGPU) {
        try {
          gpu = webgl(canvas);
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
    function lineIndices(frame, overlay, current, shown) {
      const skip = new Set(overlay.map((l) => l.edge.id));
      if (!background && (!live || lines.length <= liveLimit)) {
        const all = [];
        for (let i = 0; i < lines.length; i++) if (!skip.has(lines[i].edge.id)) all.push(i);
        return all;
      }
      const { sx, sy, camera, scale, width, height } = frame;
      if (background) {
        background.style.transform =
          'translate(' + -camera.x * sx + 'px,' + -camera.y * sy + 'px) scale(' + scale + ')';
        background.style.opacity = Math.max(0, Math.min(1, 1.4 * camera.radius - 0.24));
      }
      const indices = [];
      function trace(p) {
        if (!p) return;
        for (const edge of adjacent.get(p.id) || []) {
          if (skip.has(edge.id)) continue;
          const i = ordinals.get(edge.id);
          const { a, b } = lines[i];
          if (indices.length >= localLimit) break;
          if (p.id !== current) {
            if (Math.abs(a.x - b.x) * sx > width * 0.55 || Math.abs(a.y - b.y) * sy > height * 0.55)
              continue;
          }
          indices.push(i);
          skip.add(edge.id);
        }
      }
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
      if (live && camera.radius > 0.25) {
        // Keep the same sample across frames even when named records change.
        const stride = Math.ceil(lines.length / (liveLimit - localLimit));
        for (let i = 0; i < lines.length; i += stride)
          if (!skip.has(lines[i].edge.id)) indices.push(i);
      }
      return indices;
    }
    function draw(frame, overlay, current, shown) {
      const { width, height, camera, sx, sy } = frame;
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
      const indices = lineIndices(frame, overlay, current, shown);
      const ink = Math.min(0.31, 1.6 / Math.sqrt(Math.max(1, indices.length)));
      const focus = points.get(current)?.index ?? -1;
      const focusInk = Math.min(0.56, 1.8 / Math.sqrt(adjacent.get(current)?.length || 1));
      if (gpu) gpu.draw({ ...frame, ratio, size, ink, indices, focus, focusInk });
      else {
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        ctx.clearRect(0, 0, width, height);
        const x = (p) => width / 2 + (p.x - camera.x) * sx;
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
        ctx.globalAlpha = Math.min(1, size / 3);
        // Bound the cost of path filling on software canvases.
        for (const note of [true, false]) {
          ctx.fillStyle = note ? palette.note : palette.node;
          let count = 0;
          ctx.beginPath();
          for (const p of points.values()) {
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
