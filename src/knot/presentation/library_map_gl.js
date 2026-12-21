/* GPU buffers shared by the static overview and moving point set. */
const LibraryMapGL = (() => {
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
    uniform float ink, focusInk, size, markOpacity;
    varying float shape, distancePx, emphasis;
    void main() {
      if (shape < 1.5) {
        float opacity = 1.;
        if (shape < 0.5) {
          opacity = 1. - smoothstep(.36, .5, length(gl_PointCoord - .5));
        }
        vec4 color = shape < .5 ? entity : note;
        gl_FragColor = vec4(color.rgb, color.a * opacity * min(size / 3., 1.) * markOpacity);
      } else {
        bool navigation = shape > 2.5;
        if (navigation && mod(distancePx, 10.) > 5.) discard;
        vec4 color = mix(navigation ? note : edge, accent, emphasis * .48);
        gl_FragColor = vec4(color.rgb, color.a * mix(ink, focusInk, emphasis));
      }
    }
  `;

  /** @param {MapGL} gl */
  function setup(gl) {
    const program = gl.createProgram();
    /** @param {number} type @param {string} source */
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
    /** @type {MapUniforms} */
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
      'markOpacity',
    ])
      uniforms[name] = gl.getUniformLocation(program, name);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    let offset = 0;
    for (const [name, count] of /** @type {const} */ ([
      ['position', 2],
      ['endpoints', 2],
      ['run', 2],
      ['kind', 1],
      ['weight', 1],
    ])) {
      const location = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, count, gl.FLOAT, false, 32, offset);
      offset += count * 4;
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());

    return uniforms;
  }

  /**
   * @param {MapGL} gl
   * @param {MapUniforms} uniforms
   * @param {MapColors} palette
   */
  function applyPalette(gl, uniforms, palette) {
    for (const [uniform, css] of /** @type {const} */ ([
      ['entity', 'node'],
      ['note', 'note'],
      ['edge', 'edge'],
      ['accent', 'accent'],
    ])) {
      // The theme validator accepts RGB and RGBA in short or long hex.
      const hex = palette[css].slice(1);
      const rgba = (hex.length < 5 ? hex.replace(/./g, '$&$&') : hex).padEnd(8, 'f');
      gl.uniform4fv(
        uniforms[uniform],
        rgba.match(/../g).map((c) => parseInt(c, 16) / 255),
      );
    }
  }
  /** @param {HTMLCanvasElement} canvas @param {number} liveLimit */
  function create(canvas, liveLimit) {
    /** @type {WebGLContextAttributes} */
    const options = { depth: false, antialias: false };
    const gl = canvas.getContext('webgl2', options) || canvas.getContext('webgl', options);
    if (
      !gl ||
      (!('drawBuffers' in gl && gl.drawBuffers) && !gl.getExtension('OES_element_index_uint'))
    )
      return null;

    const uniforms = setup(gl);
    if (!uniforms) return null;
    let pointCount = 0,
      lineCount = 0;
    /** @type {Uint32Array<ArrayBuffer>} */
    let order;
    /** @type {(indices:number[])=>void} */
    let stream;
    /** @type {MapPoints} */
    let highlighted;
    return {
      /**
       * @param {MapPoints} points
       * @param {MapSegment[]} lines
       * @param {MapColors} palette
       * @param {boolean} live
       */
      load(points, lines, palette, live) {
        pointCount = points.size;
        lineCount = live ? Math.min(liveLimit, lines.length) : lines.length;
        const data = new Float32Array((pointCount + lineCount * 2) * 8);
        let i = 0;
        /**
         * @param {MapMark} p
         * @param {MapMark} a
         * @param {MapMark} b
         * @param {number} dx
         * @param {number} dy
         * @param {number} kind
         * @param {number} weight
         */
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
        /** @param {MapSegment} segment */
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

        applyPalette(gl, uniforms, palette);
        highlighted = null;
        // The end of the existing element buffer holds just the selected
        // neighbourhood. Panning and live motion reuse the same indices.
        order = new Uint32Array((live ? 0 : lines.length * 2) + pointCount);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, order.byteLength, gl.DYNAMIC_DRAW);
      },
      /** @param {MapDrawing} frame */
      draw({
        camera,
        sx,
        sy,
        scale,
        size,
        ink,
        ratio,
        focus,
        focusInk,
        indices,
        neighbourhood,
        contextInk,
        nearbySize,
      }) {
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
        if (contextInk) {
          gl.uniform1f(uniforms.markOpacity, contextInk);
          gl.drawArrays(gl.POINTS, lineCount * 2, pointCount);
        }
        if (!neighbourhood) return;
        const start = order.length - pointCount;
        const offset = start * order.BYTES_PER_ELEMENT;
        if (highlighted !== neighbourhood.nearby) {
          highlighted = neighbourhood.nearby;
          let n = start;
          for (const point of highlighted.values()) order[n++] = lineCount * 2 + point.index;
          gl.bufferSubData(gl.ELEMENT_ARRAY_BUFFER, offset, order.subarray(start, n));
        }
        gl.uniform1f(uniforms.markOpacity, 1);
        gl.uniform1f(uniforms.size, nearbySize);
        gl.drawElements(gl.POINTS, highlighted.size, gl.UNSIGNED_INT, offset);
      },
    };
  }

  return { create };
})();
