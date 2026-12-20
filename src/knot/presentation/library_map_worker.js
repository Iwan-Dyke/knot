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

  /** @param {LibraryIndex} index @param {(tree:MapTree)=>void} ready */
  function prepare(index, ready) {
    const { nodes, endpoints } = pack(index);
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
    /** @param {WorkerLayout} tree */
    function finish(tree) {
      if (cancelled) return;
      cancelled = true;
      dispose();
      ready({ ...tree, byId: index.byId });
    }
    /** @param {Event} [event] */
    function fallback(event) {
      event?.preventDefault();
      if (!cancelled) finish(compute({ nodes, endpoints }));
    }
    try {
      const script = new Blob(
        [
          createLibraryMapModel.toString(),
          '\n',
          compute.toString(),
          '\nself.onmessage = e => self.postMessage(compute(e.data));',
        ],
        { type: 'text/javascript' },
      );
      url = URL.createObjectURL(script);
      worker = new Worker(url, { name: 'KNOT graph layout' });
      worker.onmessage = (e) => finish(e.data);
      worker.onerror = worker.onmessageerror = fallback;
      // Keep the small endpoint array available for the synchronous fallback.
      worker.postMessage({ nodes, endpoints });
    } catch {
      queueMicrotask(fallback);
    }
    return () => {
      cancelled = true;
      dispose();
    };
  }
  return { prepare };
})();
