/* A file:// export has no script server. Only static viewer code goes into
   the worker script. Identifiers, labels and endpoints travel as data. */
const LibraryMapWorker = (() => {
  /** @param {LayoutInput} input @returns {WorkerLayout} */
  function compute({ nodes, endpoints }) {
    const links = [];
    for (let i = 0; i < endpoints.length; i += 3)
      links.push({
        from: nodes[endpoints[i]].id,
        to: nodes[endpoints[i + 1]].id,
        navigation: !!endpoints[i + 2],
      });
    const model = createLibraryMapModel();
    const { regions, positions, grids } = model.build(nodes, links);
    return {
      regions,
      positions,
      grids,
      edgeCount: links.length,
      density: model.density(positions, links),
    };
  }

  /** @param {LibraryIndex} index */
  function pack(index) {
    const nodes = index.nodes.map(({ id, title, role }) => ({ id, title, role }));
    const rank = new Map(nodes.map((node, i) => [node.id, i]));
    const endpoints = new Uint32Array(index.edges.length * 3);
    index.edges.forEach((e, i) => {
      endpoints[3 * i] = rank.get(e.from);
      endpoints[3 * i + 1] = rank.get(e.to);
      endpoints[3 * i + 2] = Number(e.navigation);
    });
    return { nodes, endpoints };
  }

  /**
   * @template Input, Output
   * @param {string} name
   * @param {string} dependency
   * @param {(data:Input)=>Output} calculate
   * @param {Input} input
   * @param {(data:Output)=>void} ready
   */
  function run(name, dependency, calculate, input, ready) {
    /** @type {Worker} */
    let worker;
    /** @type {string} */
    let url;
    let cancelled = false;
    function dispose() {
      worker?.terminate();
      if (url) URL.revokeObjectURL(url);
      worker = url = null;
    }
    /** @param {Output} result */
    function finish(result) {
      if (cancelled) return;
      cancelled = true;
      dispose();
      ready(result);
    }
    /** @param {Event} [event] */
    function fallback(event) {
      event?.preventDefault();
      if (!cancelled) finish(calculate(input));
    }
    try {
      const script = new Blob(
        [
          dependency,
          '\nconst calculate = ',
          calculate.toString(),
          ';\nself.onmessage = e => self.postMessage(calculate(e.data));',
        ],
        { type: 'text/javascript' },
      );
      url = URL.createObjectURL(script);
      worker = new Worker(url, { name });
      worker.onmessage = (e) => finish(e.data);
      worker.onerror = worker.onmessageerror = fallback;
      // Keep the small endpoint array available for the synchronous fallback.
      worker.postMessage(input);
    } catch {
      queueMicrotask(fallback);
    }
    return () => {
      cancelled = true;
      dispose();
    };
  }

  /** @param {LibraryIndex} index @param {(tree:MapTree)=>void} ready */
  function prepare(index, ready) {
    return run(
      'KNOT graph layout',
      createLibraryMapModel.toString(),
      compute,
      pack(index),
      (tree) => ready({ ...tree, byId: index.byId }),
    );
  }

  /**
   * @param {MapPoints} points
   * @param {LibraryEdge[]} connections
   * @param {(suggested:Map<string,PriorityReason>)=>void} ready
   */
  function guides(points, connections, ready) {
    const ids = [...points.keys()];
    const pairs = new Uint32Array(connections.length * 2);
    connections.forEach((edge, i) => {
      pairs[2 * i] = points.get(edge.from).index;
      pairs[2 * i + 1] = points.get(edge.to).index;
    });
    return run(
      'KNOT cluster guides',
      groupLibraryRecords.toString(),
      LibraryMapPriorities.automatic,
      { count: ids.length, pairs },
      (signals) => ready(LibraryMapPriorities.recommendations(ids, signals)),
    );
  }
  return { prepare, guides };
})();
