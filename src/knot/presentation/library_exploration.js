/* Filtered adjacency and bounded branch traversal. Keep display order deterministic. */
const LibraryExploration = (() => {
  const graph =
    typeof module !== 'undefined' && module.exports
      ? require('./graph_filters.js')
      : { filterGraph, initialFilters };

  /** @param {LibraryEdge[]} connections */
  function adjacency(connections) {
    /** @type {Map<string,LibraryEdge[]>} */
    const adjacent = new Map();
    /** @param {string} id @param {LibraryEdge} edge */
    function add(id, edge) {
      if (!adjacent.has(id)) adjacent.set(id, []);
      adjacent.get(id).push(edge);
    }
    for (const edge of connections) {
      add(edge.from, edge);
      if (edge.to !== edge.from) add(edge.to, edge);
    }
    return adjacent;
  }

  /**
   * @param {LibraryNode[]} nodes
   * @param {LibraryEdge[]} edges
   * @param {FilterAttribute[]} attributes
   * @param {LibraryFilters} selection
   */
  function applyFilters(nodes, edges, attributes, selection) {
    const filters = graph.initialFilters(nodes, edges, attributes);
    if (selection.status && selection.status !== 'all')
      filters.statuses = new Set([selection.status]);
    if (selection.origin && selection.origin !== 'all')
      filters.origins = new Set([selection.origin]);
    if (selection.theme) filters.themes = new Set([selection.theme]);
    if (selection.type) filters.types = new Set([selection.type]);
    filters.kind = selection.kind || '';
    filters.showThemes = false;
    filters.showNotes = selection.showNotes !== false;
    const filtered = graph.filterGraph(nodes, edges, filters, attributes);
    const connections = [...filtered.claims, ...filtered.navigation].sort((a, b) =>
      a.id.localeCompare(b.id),
    );

    return {
      connections,
      adjacent: adjacency(connections),
      attributes: filtered.attributes,
      nodes: filtered.nodes,
    };
  }

  /**
   * @param {LibraryEdge[]} edges
   * @param {string} id
   * @param {Map<string,number>} priorities
   */
  function orderedNeighbours(edges, id, priorities) {
    // The same cached adjacency serves many routes. Never sort it in place.
    return [...edges].sort((a, b) => {
      const an = a.from === id ? a.to : a.from,
        bn = b.from === id ? b.to : b.from;
      return (
        (priorities.get(an) ?? Infinity) - (priorities.get(bn) ?? Infinity) ||
        an.localeCompare(bn) ||
        a.id.localeCompare(b.id)
      );
    });
  }

  /**
   * @param {Map<string, LibraryEdge[]>} adjacent
   * @param {Exploration} state
   * @param {GraphLimits} limits
   */
  function traverse(adjacent, state, limits) {
    /** @type {Set<string>} */
    const tree = new Set();
    /** @type {Set<string>} */
    const omitted = new Set();
    const reached = new Map([[state.seed, 0]]),
      queue = [state.seed],
      expanded = new Set(state.expanded || []),
      collapsed = new Set(state.collapsed || []);
    const priorities = new Map((state.preferred || []).map((id, i) => [id, i]));
    for (let i = 0; i < queue.length; i++) {
      const id = queue[i],
        depth = reached.get(id);
      if (collapsed.has(id) || !(depth < (state.hops ?? 1) || expanded.has(id))) continue;

      const neighbours = orderedNeighbours(adjacent.get(id) || [], id, priorities);
      let added = 0;
      for (const e of neighbours) {
        const other = e.from === id ? e.to : e.from;
        if (reached.has(other)) continue;
        if (reached.size >= limits.nodes || added >= (limits.branch ?? Infinity)) {
          omitted.add(other);
          continue;
        }
        omitted.delete(other);
        added++;
        reached.set(other, depth + 1);
        queue.push(other);
        tree.add(e.id);
      }
    }

    return { reached, tree, omitted };
  }

  /**
   * @param {RecordMap} byId
   * @param {ReturnType<typeof applyFilters>} filtered
   * @param {Exploration} state
   * @param {GraphLimits} limits
   * @returns {Neighbourhood}
   */
  function project(byId, filtered, state, limits) {
    const { connections, adjacent } = filtered;
    if (state.full)
      return {
        nodes:
          byId.has(state.seed) && !filtered.nodes.some((n) => n.id === state.seed)
            ? [byId.get(state.seed), ...filtered.nodes]
            : filtered.nodes,
        edges: connections,
        omitted: 0,
        hiddenEdges: 0,
        tree: new Set(),
        depth: new Map(),
      };
    if (!byId.has(state.seed))
      return {
        nodes: [],
        edges: [],
        omitted: 0,
        hiddenEdges: 0,
        tree: new Set(),
        depth: new Map(),
      };

    const { reached, tree, omitted } = traverse(adjacent, state, limits);
    // Even at the edge limit, keep the inspected relationship and then the
    // edges used to reach each new record ahead of cross-connections.
    const all = connections.filter((e) => reached.has(e.from) && reached.has(e.to));
    all.sort(
      (a, b) =>
        Number(b.id === state.inspected) - Number(a.id === state.inspected) ||
        Number(tree.has(b.id)) - Number(tree.has(a.id)) ||
        a.id.localeCompare(b.id),
    );
    return {
      nodes: [...reached.keys()].map((id) => byId.get(id)),
      edges: all.slice(0, limits.edges),
      omitted: omitted.size,
      hiddenEdges: Math.max(0, all.length - limits.edges),
      tree,
      depth: reached,
    };
  }

  /**
   * @param {LibraryNode[]} nodes
   * @param {LibraryEdge[]} edges
   * @param {FilterAttribute[]} attributes
   * @param {RecordMap} byId
   */
  function create(nodes, edges, attributes, byId) {
    let cacheKey = '';
    /** @type {ReturnType<typeof applyFilters>} */
    let cached;
    /** @param {LibraryFilters} selection */
    function eligible(selection = {}) {
      const key = JSON.stringify(selection);
      if (cached && key === cacheKey) return cached;

      cached = applyFilters(nodes, edges, attributes, selection);
      cacheKey = key;
      return cached;
    }

    /** @param {Exploration} state @param {GraphLimits} limits */
    function neighbourhood(state, limits = { nodes: 100, edges: 300 }) {
      return project(byId, eligible(state.filters), state, limits);
    }
    return { eligible, neighbourhood };
  }
  return { create };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryExploration;
