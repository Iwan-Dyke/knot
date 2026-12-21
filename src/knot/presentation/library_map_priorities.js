/* Map label priorities never feed back into record order, geometry or evidence. */
const LibraryMapPriorities = (() => {
  // This function also runs in a short-lived offline worker. Indices follow
  // the same stable order as the Live network solver, including on a tie.
  /** @param {{count:number, pairs:Uint32Array}} input */
  function automatic({ count, pairs }) {
    const partition =
      typeof groupLibraryRecords === 'function'
        ? groupLibraryRecords
        : require('./library_clusters.js').groupLibraryRecords;
    const { neighbours, groups } = partition(count, pairs);
    const local = new Uint32Array(count);
    /** @type {Map<number,number>} */
    const hubs = new Map();
    const bridges = [];
    for (let i = 0; i < count; i++) {
      const group = groups[i];
      if (group === -1) continue;
      for (const j of neighbours[i]) if (group === groups[j]) local[i]++;
      // A pair or a short chain has no centre worth promoting. Give each
      // well-connected group one representative, even beside a larger one.
      const hub = hubs.get(group);
      if (local[i] >= 3 && (hub === undefined || local[i] > local[hub])) hubs.set(group, i);
      // A record must touch both its own group and another. This is a
      // cross-group link, not a claim that removing it disconnects the graph.
      if (local[i] && local[i] < neighbours[i].size) bridges.push(i);
    }
    return { hubs: [...hubs.values()], bridges };
  }

  /**
   * @param {string[]} ids
   * @param {ReturnType<typeof automatic>} signals
   */
  function recommendations(ids, { hubs, bridges }) {
    /** @type {Map<string,PriorityReason>} */
    const result = new Map();
    for (const i of bridges) result.set(ids[i], 'bridge');
    for (const i of hubs) result.set(ids[i], result.has(ids[i]) ? 'hub-bridge' : 'hub');
    return result;
  }

  /**
   * @param {GraphPriorities} settings
   * @param {Map<string,PriorityReason>} suggested
   */
  function plan(settings, suggested) {
    /** @type {Map<string,MapPriority>} */
    const result = new Map();
    const saved = settings?.records || {};
    for (const [id, level] of Object.entries(saved)) {
      if (level !== 'normal') result.set(id, { level, reason: 'saved' });
    }
    if (settings?.automatic) {
      for (const [id, reason] of suggested) {
        if (Object.hasOwn(saved, id)) continue;
        result.set(id, { level: reason === 'bridge' ? 'important' : 'landmark', reason });
      }
    }
    return result;
  }

  /** @param {MapPriority} priority */
  function describe({ level, reason }) {
    const name = level === 'landmark' ? 'Landmark' : 'Important';
    const why = {
      saved: 'Saved map priority',
      hub: 'Cluster hub',
      'hub-bridge': 'Cluster hub linking groups',
      bridge: 'Links groups',
    };
    return name + ' · ' + why[reason];
  }
  return { automatic, recommendations, plan, describe };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapPriorities;
