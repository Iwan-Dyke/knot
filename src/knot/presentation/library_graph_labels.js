/* Paint manual graph labels in screen pixels so camera fit cannot fade or shrink them. */
const LibraryGraphLabels = (() => {
  /** @param {HTMLElement} canvas @param {ViewerPalette} palette */
  function create(canvas, palette) {
    /** @type {LibraryRecord[]} */
    let ordered = [];
    /** @type {Set<string> | null} */
    let foreground = null;
    /** @type {(Point & {id:string; w:number; h:number})[]} */
    let boxes = [];
    /** @type {Map<string,{count:number;label:string}>} */
    const context = new Map();
    /** @type {Map<string,{title:string;width:number}>} */
    const text = new Map();
    /**
     * @param {LibraryRecord[]} nodes
     * @param {string} selected
     * @param {string} seed
     * @param {LibraryEdge} edge
     * @param {LibraryEdge[]} edges
     */
    function prepare(nodes, selected, seed, edge, edges) {
      // Only summarise drawn, direct relationships to the selected record.
      context.clear();
      for (const e of edges) {
        if (e.from !== selected && e.to !== selected) continue;
        const other = e.from === selected ? e.to : e.from;
        const previous = context.get(other);
        context.set(other, {
          count: (previous?.count || 0) + 1,
          label:
            (e.from === selected ? '→ ' : '← ') +
            e.label +
            ' · ' +
            (e.navigation ? 'Navigation' : e.status),
        });
      }
      // At the root respect the branch depth chosen by the reader. Selecting
      // another record brings its drawn connections in front of the tree.
      foreground =
        selected !== seed && nodes.some((n) => n.id === selected)
          ? new Set([selected, ...context.keys(), edge?.from, edge?.to])
          : null;
      const priority = new Set([selected, seed, edge?.from, edge?.to]);
      /** @param {LibraryRecord} n */
      const order = (n) => (foreground && !foreground.has(n.id) ? 2 : priority.has(n.id) ? 0 : 1);
      ordered = [...nodes].sort((a, b) => order(a) - order(b));
      return foreground;
    }

    /** @param {CanvasRenderingContext2D} ctx @param {string} fullTitle */
    function measure(ctx, fullTitle) {
      const cached = text.get(fullTitle);
      if (cached) return cached;
      let title = fullTitle;
      if (ctx.measureText(title).width > 168) {
        let low = 0,
          high = title.length;
        while (low < high) {
          const mid = Math.ceil((low + high) / 2);
          if (ctx.measureText(title.slice(0, mid) + '…').width <= 168) low = mid;
          else high = mid - 1;
        }
        title = title.slice(0, low) + '…';
      }

      const label = { title, width: Math.ceil(ctx.measureText(title).width) + 8 };
      text.set(fullTitle, label);
      return label;
    }
    /**
     * @param {CanvasRenderingContext2D} ctx
     * @param {VisNetwork} network
     * @param {number} fitScale
     */
    function paint(ctx, network, fitScale) {
      const width = canvas.clientWidth,
        height = canvas.clientHeight;
      if (!width || !height) return;
      const ratio = ctx.canvas.width / width;
      boxes = [];
      ctx.save();
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.font = '14px ' + palette.fonts.graph + ', sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      const zoom = network.getScale();
      const limit = Math.max(6, Math.floor((width * height) / 6500));
      for (const record of ordered) {
        if (boxes.length >= limit) break;
        const node = network.body.nodes[record.id];
        if (!node) continue;
        const point = network.canvasToDOM(node);
        if (point.x < 0 || point.x > width || point.y < 0 || point.y > height) continue;

        const label = measure(ctx, record.title);
        const relation = zoom > fitScale * 1.05 && context.get(record.id);
        const detail = !relation
          ? ''
          : relation.count > 1
            ? relation.count + ' connections'
            : relation.label;
        const w = Math.min(width - 2, Math.max(label.width, ctx.measureText(detail).width + 8)),
          h = detail ? 40 : 21;
        const offset = Math.max(12, 16 * zoom + 3);
        const offsets = [
          [-w / 2, offset],
          [-w / 2, -h - offset],
          [offset, -h / 2],
          [-w - offset, -h / 2],
        ];
        for (const [dx, dy] of offsets) {
          const x = Math.max(1, Math.min(width - w - 1, point.x + dx)),
            y = point.y + dy;
          if (
            y < 1 ||
            y + h >= height ||
            boxes.some(
              (b) => x < b.x + b.w + 3 && b.x < x + w + 3 && y < b.y + b.h + 2 && b.y < y + h + 2,
            )
          )
            continue;
          boxes.push({ id: record.id, x, y, w, h });
          ctx.globalAlpha = foreground && !foreground.has(record.id) ? 0.09 : 1;
          ctx.fillStyle = palette.colors.panel;
          ctx.fillRect(x, y, w, h);
          ctx.fillStyle = palette.colors.text;
          ctx.fillText(label.title, x + 4, y + 10.5);
          if (detail) {
            ctx.fillStyle = palette.colors.muted;
            ctx.fillText(detail, x + 4, y + 29, w - 8);
          }
          break;
        }
      }
      ctx.restore();
    }
    /** @param {Point} p */
    function hit(p) {
      return boxes.find((b) => p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h)
        ?.id;
    }
    return { prepare, paint, hit };
  }
  return { create };
})();
