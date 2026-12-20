/* Screen-space placement for a stable, zoomable geography. Only label-sized
   neighbourhoods make room. Offsets never affect the graph or its ranking. */
const LibraryMapLayout = (() => {
  const intersects = (a, b, pad = 0) =>
    a.left < b.right + pad &&
    a.right + pad > b.left &&
    a.top < b.bottom + pad &&
    a.bottom + pad > b.top;

  function levelFor(radius, last) {
    const level = Math.log(1 / radius) / Math.log(1.12);
    // Different thresholds in each direction stop trackpad jitter flickering
    // between two sets of records. The camera itself has no steps.
    if (last == null) return Math.max(0, Math.round(level));
    return Math.max(0, level > last ? Math.floor(level + 0.22) : Math.ceil(level - 0.34));
  }

  const offsets = [[0, 0]];
  for (const distance of [34, 68, 102, 136])
    for (let i = 0; i < 12; i++) {
      const angle = (i * Math.PI) / 6;
      offsets.push([
        Math.round(distance * 1.25 * Math.cos(angle)),
        Math.round(distance * Math.sin(angle)),
      ]);
    }

  function place(frame, camera, saved, aim) {
    const { width, height, points, selected, measure } = frame;
    const level = levelFor(camera.radius, saved?.level);
    const budget = Math.min(
      40,
      Math.max(3, Math.floor((width * height) / 86000)) + Math.min(14, level * 2),
    );
    const previous = new Map(saved?.slots.map((slot, order) => [slot.id, { ...slot, order }]));
    const sy = (height * 0.39) / camera.radius,
      sx = (width * 0.39) / camera.radius;
    // One candidate per small screen cell bounds measurement and collision
    // work on a dense overview. Count every remaining record in its cell.
    const candidates = [],
      outside = [],
      cells = new Map();
    const dense = points.length > 60;
    const columns = Math.ceil(width / 78);
    let total = 0,
      linked = 0;
    for (const p of points) {
      const old = previous.get(p.id);
      const x = width / 2 + (p.x - camera.x) * sx;
      const y = height / 2 + (p.y - camera.y) * sy;
      // Scale the pointer target's local displacement with the camera. The
      // pointer stays on the same name even if that mark had to make room.
      if (old && p.id === aim?.id) {
        old.dx *= saved.radius / camera.radius;
        old.dy *= saved.radius / camera.radius;
      }
      const cx = x + (old?.dx || 0),
        cy = y + (old?.dy || 0);
      if (cx < 15 || cy < 15 || cx > width - 15 || cy > height - 15) {
        // Keep a displaced mark just outside the viewport from reappearing
        // in its original location on the very next frame.
        if (old && x > -180 && x < width + 180 && y > -180 && y < height + 180)
          outside.push({ id: p.id, dx: old.dx, dy: old.dy });
        continue;
      }
      const distance = aim ? Math.hypot(x - aim.x, y - aim.y) : 0;
      // Existing names survive a zoom. New names favour nearby linked notes.
      const priority = aim
        ? distance / 100 + (p.note ? 0 : 1) + (p.linked ? 0 : 1)
        : dense
          ? (p.linked ? 0 : 2) + (p.note ? 0 : 1)
          : (p.note ? 2 : 0) + (p.linked ? 0 : 1);
      const rank = p.id === selected ? -2 : p.id === aim?.id ? -1 : (old?.order ?? 100 + priority);
      total++;
      if (!dense) {
        candidates.push({ id: p.id, x, y, rank, old });
        continue;
      }
      const col = Math.floor(x / 78),
        row = Math.floor(y / 52);
      const key = row * columns + col;
      if (!cells.has(key)) cells.set(key, { x: (col + 0.5) * 78, y: (row + 0.5) * 52, count: 0 });
      const cell = cells.get(key);
      cell.count++;
      if (rank < 100 || (p.linked && linked++ < Math.ceil(budget / 2)))
        candidates.push({ id: p.id, x, y, rank, cell, old });
      else if (!cell.best || cell.best.rank > rank) cell.best = { id: p.id, x, y, rank, cell };
    }
    for (const cell of cells.values()) if (cell.best) candidates.push(cell.best);
    candidates.sort((a, b) => a.rank - b.rank);
    const shown = [],
      grouped = [];
    const spacing = Math.min(275, Math.sqrt((width * height) / budget), width * 0.43);
    for (const [index, p] of candidates.entries()) {
      let match;
      if (shown.length < budget && index < budget * 4) {
        const { w, h } = measure(p.id);
        let best = Infinity;
        const attempt = (dx, dy, retain = false) => {
          const x = p.x + dx,
            y = p.y + dy;
          if (x < 15 || x > width - 15 || y < 15 || y > height - 15) return false;
          const left = Math.max(4, Math.min(width - w - 4, x - w / 2));
          const top = y + h + 18 <= height ? y + 13 : y - h - 13;
          const box = {
            left,
            right: left + w,
            top: Math.min(y - 13, top),
            bottom: Math.max(y + 13, top + h),
          };
          if (
            box.top < 2 ||
            box.bottom > height - 2 ||
            shown.some((q) => intersects(q.box, box, 8))
          )
            return false;
          let nearest = spacing;
          for (const q of shown) nearest = Math.min(nearest, Math.hypot(q.x - x, q.y - y));
          const cost =
            Math.hypot(dx, dy) +
            (spacing - nearest) * 2.3 +
            (top < y ? 56 : 0) +
            Math.abs(left + w / 2 - x) * 2;
          if (!retain && cost >= best) return false;
          best = cost;
          match = { id: p.id, x, y, dx, dy, box, left, top, grouped: 0 };
          return true;
        };
        if (p.old) attempt(p.old.dx, p.old.dy, true);
        if (!match) {
          for (const [dx, dy] of offsets) {
            attempt(dx, dy);
            if (best === 0) break;
          }
        }
      }
      if (match) {
        shown.push(match);
        if (p.cell) p.cell.count--;
      } else if (!p.cell) grouped.push({ x: p.x, y: p.y, count: 1 });
    }
    for (const cell of cells.values()) if (cell.count) grouped.push(cell);
    // A count describes proximity, never an extra relationship or claim.
    for (const p of grouped) {
      let nearest,
        best = Infinity;
      for (const q of shown) {
        const d = (p.x - q.x) ** 2 + (p.y - q.y) ** 2;
        if (d < best) {
          best = d;
          nearest = q;
        }
      }
      if (nearest) nearest.grouped += p.count;
    }
    return {
      shown,
      grouped: total - shown.length,
      saved: {
        level,
        radius: camera.radius,
        slots: shown.map(({ id, dx, dy }) => ({ id, dx, dy })).concat(outside.slice(-40)),
      },
    };
  }

  // Count badges yield to names, arrowheads and verbs. The legend always
  // includes the full total even if a particular badge cannot be placed.
  function badge(p, boxes, width, height) {
    const w = 22 + String(p.grouped).length * 8,
      h = 22;
    for (const dx of [17, -17 - w]) {
      const left = Math.round(p.x + dx),
        top = Math.round(p.y - h / 2);
      const box = { left, top, right: left + w, bottom: top + h };
      if (left < 2 || top < 2 || box.right > width - 2 || box.bottom > height - 2) continue;
      if (!boxes.some((b) => intersects(b, box, 1))) return box;
    }
    return null;
  }
  return { place, levelFor, intersects, badge };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapLayout;
