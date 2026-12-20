/* Layout geometry and motion own no knowledge or navigation state. */
const LibraryLayout = (() => {
  /**
   * @param {VisibleGraph} visible
   * @param {GraphPositions} positions
   * @param {string} seed
   * @param {number} spacing
   */
  function placeBranches(visible, positions, seed, spacing) {
    /** @type {Map<number,string[]>} */
    const levels = new Map();
    for (const n of visible.nodes) {
      const depth = visible.depth.get(n.id) || 0;
      if (!levels.has(depth)) levels.set(depth, []);
      levels.get(depth).push(n.id);
    }
    for (const [depth, ids] of levels) {
      ids.sort();
      ids.forEach((id, i) => {
        if (!positions[id]) {
          const angle = (2 * Math.PI * i) / ids.length - Math.PI / 2;
          const centre = positions[seed] || { x: 0, y: 0 };
          const radius = (depth * 270 * spacing) / 100;
          positions[id] = {
            x: centre.x + Math.cos(angle) * radius,
            y: centre.y + Math.sin(angle) * radius,
          };
        }
      });
    }
  }

  /**
   * @param {GraphPositions} positions
   * @param {number} ratio
   * @param {string} anchor
   */
  function scalePositions(positions, ratio, anchor) {
    const centre = positions[anchor] || { x: 0, y: 0 };
    return Object.fromEntries(
      Object.entries(positions).map(([id, point]) => [
        id,
        {
          x: centre.x + (point.x - centre.x) * ratio,
          y: centre.y + (point.y - centre.y) * ratio,
        },
      ]),
    );
  }
  /** @param {BranchNetwork} network */
  function create(network) {
    let previous = '';
    return {
      /** @param {boolean} enabled */
      update(enabled, spacing = 100, focused = false) {
        const key = `${enabled}:${spacing}:${focused}`;
        if (key === previous) return;
        previous = key;
        const scale = spacing / 100;
        network.setOptions({
          physics: {
            enabled,
            solver: 'barnesHut',
            stabilization: { enabled: false, fit: false },
            barnesHut: {
              springLength: 170 * scale,
              // A bounded neighbourhood needs room for labels around a highly
              // connected centre; full-network forces retain their existing scale.
              gravitationalConstant: (focused ? -50000 : -6000) * scale * scale,
              avoidOverlap: focused ? 1 : 0,
            },
          },
        });
        if (enabled) network.startSimulation();
        else network.stopSimulation();
      },
    };
  }
  return { create, scalePositions, placeBranches };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryLayout;
