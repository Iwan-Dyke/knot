/* Paint manual graph labels in screen pixels so camera fit cannot fade or shrink them. */
const LibraryGraphLabels = (() => {
  function create(canvas, palette) {
    let ordered = [],
      boxes = [];
    const text = new Map();
    function prepare(nodes, selected, seed, edge) {
      const priority = new Set([selected, seed, edge?.from, edge?.to]);
      ordered = [...nodes].sort((a, b) => Number(priority.has(b.id)) - Number(priority.has(a.id)));
    }
    function paint(ctx, network) {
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
      const limit = Math.max(6, Math.floor((width * height) / 6500));
      for (const record of ordered) {
        if (boxes.length >= limit) break;
        const node = network.body.nodes[record.id];
        if (!node) continue;
        const point = network.canvasToDOM(node);
        if (point.x < 0 || point.x > width || point.y < 0 || point.y > height) continue;
        let label = text.get(record.title);
        if (!label) {
          let title = record.title;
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
          label = { title, width: Math.ceil(ctx.measureText(title).width) + 8 };
          text.set(record.title, label);
        }
        const w = label.width,
          h = 21;
        const offsets = [
          [-w / 2, 12],
          [-w / 2, -h - 12],
          [13, -h / 2],
          [-w - 13, -h / 2],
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
          ctx.fillStyle = palette.colors.panel;
          ctx.fillRect(x, y, w, h);
          ctx.fillStyle = palette.colors.text;
          ctx.fillText(label.title, x + 4, y + h / 2);
          break;
        }
      }
      ctx.restore();
    }
    function hit(p) {
      return boxes.find((b) => p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h)
        ?.id;
    }
    return { prepare, paint, hit };
  }
  return { create };
})();
