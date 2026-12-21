/* Compute guides once per eligible set of edges. Zoom, pan and the live
   simulation only consult the resulting record IDs. */
const LibraryMapGuides = (() => {
  /**
   * @param {LibraryIndex} index
   * @param {(priorities:Map<string,MapPriority>)=>void} apply
   */
  function create(index, apply) {
    const toggle = LibraryDOM.byId('cluster-guides');
    /** @type {GraphPriorities} */
    let settings;
    /** @type {MapPoints} */
    let points;
    /** @type {string} */
    let selected;
    /** @type {LibraryEdge[]} */
    let connections;
    /** @type {Map<string, PriorityReason>} */
    let suggestions;
    /** @type {()=>void} */
    let cancel;

    function update() {
      if (!points) return;
      const automatic = editor ? settings.automatic : toggle.checked;
      if (!automatic) {
        cancel?.();
        cancel = null;
      } else if (!suggestions && !cancel && connections.length) {
        cancel = LibraryMapWorker.guides(points, connections, (results) => {
          cancel = null;
          suggestions = results;
          update();
        });
      }
      const plan = LibraryMapPriorities.plan(
        { automatic, records: settings?.records || {} },
        suggestions || new Map(),
      );
      editor?.select(index.byId.get(selected), plan.get(selected));
      apply(plan);
    }

    const editor = index.model.authoring && LibraryPriorityEditor.create(index, update);
    if (!editor) toggle.addEventListener('change', update);

    // A tab-only choice survives navigation and filtering. An owner refresh
    // replaces the settings, even while the map is empty or still loading.
    function configure() {
      if (settings === index.model.graph_priorities) return;
      settings = index.model.graph_priorities;
      toggle.checked = !!settings?.automatic;
    }

    function stop() {
      cancel?.();
      cancel = null;
      points = null;
      editor?.select(null);
    }
    /**
     * @param {MapPoints} marks
     * @param {LibraryEdge[]} edges
     * @param {string} id
     */
    function prepare(marks, edges, id) {
      if (connections !== edges) {
        cancel?.();
        cancel = null;
        suggestions = null;
        connections = edges;
      }
      points = marks;
      selected = id;
      update();
    }
    return { configure, prepare, stop };
  }
  return { create };
})();
