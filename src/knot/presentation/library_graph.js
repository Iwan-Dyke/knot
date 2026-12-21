/* Two map layouts share a camera and renderer. Branch and Idle use vis. */
const LibraryGraph = (() => {
  /** @param {LibraryIndex} index @param {GraphActions} actions */
  function create(index, { navigate, changed, selected, route, citation, placeContext }) {
    const $ = LibraryDOM.byId,
      styles = LibraryGraphStyle.create(index.model.palette),
      reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

    /** @type {VisNetwork | null} */
    let network = null;
    /** @type {ReturnType<typeof LibraryLayout.create>} */
    let motion;
    /** @type {VisData<VisItem>} */
    let nodeSet;
    /** @type {VisData<VisItem>} */
    let edgeSet;
    /** @type {GraphLayouts} */
    let layouts = {};
    /** @type {GraphPositions} */
    let positions = {};
    /** @type {VisibleGraph} */
    let visible = null;
    /** @type {string | null} */
    let lastSeed = null;
    let restoredPositions = false;
    let active = false,
      ambient = false,
      manualScene = true,
      onMap = false,
      layoutSource = index.nodes;

    /** @type {GraphState} */
    let state = {
      seed: null,
      hops: 1,
      expanded: [],
      collapsed: [],
      preferred: [],
      filters: {},
      cross: false,
      extra: 0,
      inspected: null,
      full: false,
      branches: false,
      live: !reducedMotion.matches,
      focusedLive: false,
      spacing: 100,
    };

    /** @type {Navigate} */
    const follow = (destination, options) => {
      navigate(destination, options);
      if (destination.id && destination.view === 'graph') LibraryGraphNote.reveal();
    };
    const inspector = LibraryConnections.create(index, {
      navigate,
      citation,
      inspect,
      focus,
      branch,
    });
    const map = LibraryMap.create(index, {
      navigate: follow,
      relationship: inspector.relationship,
      inspect,
      fit: overview,
      moved: () => {
        if (active && onMap) changed();
      },
      onFrame: (nodes, edges) => {
        if (!state.full) visible = { nodes, edges };
      },
    });
    const labels = LibraryGraphLabels.create($('graph-canvas'), index.model.palette);
    const liveLayout = () => (state.full ? state.live : state.focusedLive);
    const savePositions = () => {
      if (network && !ambient && manualScene && !onMap)
        Object.assign(positions, network.getPositions());
    };
    function rememberLayout() {
      if (onMap) return;
      savePositions();
      layouts.focused = {
        seed: state.seed,
        spacing: state.spacing,
        fitScale: state.fitScale,
        positions: structuredClone(positions),
        camera:
          network && manualScene && !onMap
            ? { position: network.getViewPosition(), scale: network.getScale() }
            : state.camera || null,
      };
    }
    function getState() {
      rememberLayout();
      return {
        ...structuredClone(state),
        mapOpen: onMap ? map.snapshot() || state.mapOpen : null,
        layouts: structuredClone(layouts),
        positions: { ...positions },
        camera:
          network && manualScene && !onMap
            ? { position: network.getViewPosition(), scale: network.getScale() }
            : state.camera || null,
      };
    }
    /** @param {Partial<GraphState>} next */
    function setState(next) {
      if (next.branches === false && state.branches) rememberLayout();
      state = { ...state, ...next };
      if (next.layouts) layouts = structuredClone(next.layouts);
      positions = next.positions || {};
      lastSeed = state.seed;
      restoredPositions = true;
      sync();
    }
    function sync() {
      LibraryGraphControls.sync(state);
      syncMotion();
    }
    function syncMotion() {
      const usable = (state.full || !onMap) && visible?.nodes.length > 1;
      const enabled = !!(active && !ambient && !document.hidden && usable && liveLayout());
      motion?.update(enabled && !onMap && !state.full, state.spacing, true);
      map.syncMotion(enabled && state.full, state.spacing, selected());
      $('node-spacing-value').textContent = `${state.spacing}%`;
      $('node-spacing').setAttribute('aria-valuetext', `${state.spacing}%`);
      const toggle = $('layout-toggle');
      const action = liveLayout() ? 'Pause' : state.full ? 'Resume' : 'Live';
      toggle.textContent = state.full ? action : action + ' layout';
      toggle.setAttribute('aria-label', action + ' layout');
      toggle.disabled = !usable;
    }
    /** @param {boolean} value */
    function setActive(value) {
      if (!value && active && onMap) {
        state.mapOpen = map.snapshot();
        map.stop();
      }
      active = value;
      syncMotion();
    }

    function draw() {
      if (layoutSource !== index.nodes) {
        // An owner edit can add records or change rank order.
        layoutSource = index.nodes;
        state.mapOpen = null;
        layouts = {};
      }
      const camera = network
        ? { position: network.getViewPosition(), scale: network.getScale() }
        : null;
      const refocus =
        lastSeed !== state.seed || (restoredPositions && !Object.keys(positions).length);
      if (!restoredPositions) savePositions();
      restoredPositions = false;
      if (lastSeed !== state.seed) {
        positions = {};
        lastSeed = state.seed;
      }
      const selection = route();
      onMap =
        state.full ||
        (!state.branches && (!selection.id || !!selection.map || index.byId.has(selection.id)));

      LibraryGraphControls.mode(state, selection, onMap);
      placeContext();
      LibraryGraphNote.render(index, selection.id, state, onMap, navigate, changed);
      if (onMap) drawMap(selection);
      else drawBranches(camera, refocus);
    }

    /** @param {LibraryRoute} selection */
    function drawMap(selection) {
      const detail = $('active-relationship');
      $('graph-panel').classList.remove('graph-start');
      $('map-sheet').append(detail);
      const filtered = index.eligible(state.filters);
      if (state.seed !== selection.id) state.inspected = null;
      state.seed = selection.id;
      if (selection.map || !index.byId.has(selection.id)) state.mapFocus = null;
      else if (state.mapFocus?.id !== selection.id) {
        // Following a neighbour keeps the distance. A plain click replaces
        // a multi-selection, and a new record always has a way out.
        state.mapFocus = { id: selection.id, extra: [], hops: state.mapFocus?.hops || null };
      }
      $('graph-status').textContent =
        selection.id && index.byId.has(selection.id) && !filtered.adjacent.has(selection.id)
          ? emptyMessage(selection.id)
          : '';
      showDetail(filtered.connections.find((e) => e.id === state.inspected));
      $('map-preview').hidden = !!state.inspected;
      visible = { nodes: [], edges: [] };
      // An unfiltered map includes isolated entities too. Keep the shared
      // eligibility rules unchanged for filters, other layouts and Idle.
      const f = state.filters;
      const all =
        (!f.status || f.status === 'all') &&
        (!f.origin || f.origin === 'all') &&
        !f.kind &&
        !f.type &&
        !f.theme &&
        f.showNotes !== false;
      const display = all ? { ...filtered, nodes: index.nodes } : filtered;
      if (state.full) {
        // Keep the complete eligible scope for navigation and text access,
        // independent of how many labels currently fit.
        const root = index.byId.get(selection.id);
        visible = {
          nodes:
            root && !display.nodes.some((n) => n.id === root.id)
              ? [root, ...display.nodes]
              : display.nodes,
          edges: display.connections,
        };
      }
      map.render(
        selection,
        display,
        state.inspected,
        state.mapOpen,
        state.full ? state.filters : null,
        state.mapFocus,
      );
      state.mapOpen = null;
      connections();
      sync();
    }
    /** @param {BranchCamera | null} camera @param {boolean} refocus */
    function drawBranches(camera, refocus) {
      const detail = $('active-relationship');
      map.stop();
      $('connections-panel').before(detail);
      const budget = Math.min(
        100,
        11 +
          state.extra +
          6 * (state.expanded.length + Math.max(0, state.hops - 1)) +
          state.preferred.length,
      );
      visible = index.neighbourhood(state, {
        nodes: budget,
        edges: 300,
        branch: 10 + state.extra + state.preferred.length,
      });
      $('camera-controls').hidden = !visible.nodes.length;
      $('show-neighbours').hidden = !visible.omitted || budget >= 100;
      $('graph-panel').classList.toggle('graph-start', !state.seed);
      $('graph-empty').hidden = !!visible.nodes.length;
      $('graph-canvas').hidden = !visible.nodes.length;
      $('hop-count').textContent = `${state.hops} hop${state.hops === 1 ? '' : 's'}`;
      $('hop-less').disabled = state.hops === 0;
      $('hop-more').disabled = !state.seed;
      const allEdges = visible.edges.filter(
        (e) => state.cross || visible.tree.has(e.id) || e.id === state.inspected,
      );
      $('graph-status').textContent = visible.nodes.length
        ? `${visible.nodes.length} record${visible.nodes.length === 1 ? '' : 's'} · ${allEdges.length} connections shown` +
          (visible.omitted
            ? ` · ${visible.omitted} more neighbouring records; choose them in Connections.`
            : '') +
          (visible.hiddenEdges
            ? ` · ${visible.hiddenEdges} additional connections outside the 300-connection limit.`
            : '') +
          (!state.cross && visible.edges.length > allEdges.length
            ? ` · ${visible.edges.length - allEdges.length} cross-links hidden.`
            : '') +
          (visible.nodes.length === 1 ? ' · ' + emptyMessage(state.seed) : '')
        : 'Search or choose a record to start.';
      const inspected = index
        .eligible(state.filters)
        .connections.find((e) => e.id === state.inspected);
      if (
        !inspected ||
        (!visible.nodes.some((n) => n.id === inspected.from) &&
          !visible.nodes.some((n) => n.id === inspected.to))
      )
        state.inspected = null;
      showDetail(state.inspected && inspected);
      if (visible.nodes.length) {
        LibraryLayout.placeBranches(visible, positions, state.seed, state.spacing);
        renderNetwork({ ...visible, edges: allEdges }, positions, selected(), state.inspected);
        if (state.camera) network.moveTo({ ...state.camera, animation: false });
        else if (camera && !refocus) network.moveTo({ ...camera, animation: false });
        else fit();
        state.camera = null;
      }
      if (!visible.nodes.length && network && !manualScene) {
        nodeSet.clear();
        edgeSet.clear();
      }
      manualScene = true;
      sync();
      connections();
    }

    /** @param {LibraryEdge | null} edge */
    function showDetail(edge) {
      state.inspected = edge?.id || null;

      inspector.showDetail(edge, onMap);
    }

    function createNetwork() {
      nodeSet = new vis.DataSet();
      edgeSet = new vis.DataSet();
      network = new vis.Network(
        $('graph-canvas'),
        { nodes: nodeSet, edges: edgeSet },
        {
          physics: false,
          layout: { improvedLayout: false },
          interaction: {
            hover: false,
            keyboard: { enabled: true, bindToWindow: false },
            navigationButtons: false,
          },
          nodes: { chosen: true },
          edges: { selectionWidth: 2 },
        },
      );
      motion = LibraryLayout.create(network);
      network.on('afterDrawing', (ctx) => {
        if (!ambient && active) labels.paint(ctx, network, state.fitScale);
      });
      network.on('click', (params) => {
        if (ambient) return;
        const id = params.nodes[0] || labels.hit(params.pointer.DOM);
        if (id) follow({ view: 'graph', id });
        else if (params.edges.length) inspect(params.edges[0]);
        else if (state.seed && selected() !== state.seed) follow({ view: 'graph', id: state.seed });
      });
      network.on('doubleClick', (params) => {
        const id = params.nodes[0] || (!ambient && labels.hit(params.pointer.DOM));
        if (!ambient && id) focus(id);
      });
      network.on('dragEnd', () => {
        if (ambient) return;
        savePositions();
        changed();
      });
      network.on('zoom', () => {
        if (!ambient) changed();
      });
    }
    /**
     * @param {GraphScene} scene
     * @param {GraphPositions} layout
     * @param {string} id
     * @param {string | null} [highlighted]
     */
    function renderNetwork(scene, layout, id, highlighted = null) {
      const style = ambient ? styles.idle : styles.manual;
      const visualNodes = scene.nodes.map((n) => ({ ...style.node(n, id), ...layout[n.id] }));
      const visualEdges = scene.edges.map((e) => style.edge(e, highlighted));
      if (!ambient) {
        const chosen = scene.edges.find((e) => e.id === highlighted);
        const foreground = labels.prepare(scene.nodes, id, state.seed, chosen, scene.edges);
        for (const node of visualNodes) {
          node.label = ' ';
          if (foreground && !foreground.has(node.id)) node.opacity = 0.1;
          if (chosen && [chosen.from, chosen.to].includes(node.id)) node.borderWidth = 4;
        }
        for (const edge of visualEdges) {
          edge.label = ' ';
          if (foreground && edge.from !== id && edge.to !== id && edge.id !== chosen?.id)
            edge.color = { ...edge.color, opacity: 0.06 };
          else if (chosen) {
            edge.color = { ...edge.color, opacity: edge.id === chosen.id ? 1 : 0.22 };
            if (edge.id === chosen.id) edge.width = 4;
          }
        }
      }

      if (!network) createNetwork();
      const wanted = new Set(visualNodes.map((n) => n.id));
      nodeSet.remove(nodeSet.getIds().filter((id) => !wanted.has(id)));
      nodeSet.update(visualNodes);
      const wantedEdges = new Set(visualEdges.map((e) => e.id));
      edgeSet.remove(edgeSet.getIds().filter((id) => !wantedEdges.has(id)));
      edgeSet.update(visualEdges);
      if (ambient) network.unselectAll();
      else if (id && wanted.has(id)) network.selectNodes([id], false);
    }
    /**
     * @param {GraphScene} scene
     * @param {(id:string)=>number} opacity
     * @param {(id:string)=>number} focus
     * @param {string | null} [highlighted]
     */
    function idleFrame(scene, opacity, focus, highlighted = null) {
      nodeSet.update(
        scene.nodes.map((n) => styles.idle.frameNode(n.id, opacity(n.id), focus(n.id))),
      );
      edgeSet.update(scene.edges.map((e) => styles.idle.frameEdge(e, opacity, highlighted)));
    }
    /**
     * @param {GraphScene} scene
     * @param {GraphPositions} layout
     * @param {string} id
     * @param {string | null} highlighted
     */
    function showIdle(scene, layout, id, highlighted) {
      ambient = true;
      // Returning to Library need not redraw Graph yet; never save these as manual coordinates.
      manualScene = false;
      setActive(false);
      $('graph-canvas').hidden = false;
      renderNetwork(scene, layout, id, highlighted);
      motion.update(false);
      network.setOptions({
        interaction: {
          dragNodes: false,
          dragView: false,
          zoomView: false,
          keyboard: { enabled: false },
          navigationButtons: false,
        },
      });
      network.redraw();
      return network;
    }
    function leaveIdle() {
      ambient = false;
      if (network)
        network.setOptions({
          interaction: {
            dragNodes: true,
            dragView: true,
            zoomView: true,
            keyboard: { enabled: true, bindToWindow: false },
            navigationButtons: false,
          },
        });
    }
    /** @param {string} id */
    function emptyMessage(id) {
      if (!id) return 'Select a record to see connections.';
      if (index.eligible(state.filters).adjacent.has(id))
        return state.hops === 0
          ? 'Add a hop to show neighbours.'
          : 'No other records in this branch.';
      if (index.incoming.has(id) || index.outgoing.has(id))
        return 'Connections hidden by filters. Clear filters to show them.';
      return 'No saved connections for this record.';
    }

    function connections() {
      inspector.render({
        id: selected() || state.seed,
        state,
        visible,
        onMap,
        follow: onMap ? map.follow : follow,
        emptyMessage,
      });
    }

    /**
     * @param {string} parent
     * @param {string} target
     * @param {BranchAction} action
     */
    function branch(parent, target, action) {
      if (action === 'include') include(parent, target);
      else if (action === 'collapse') {
        state.expanded = state.expanded.filter((n) => n !== target);
        state.collapsed.push(target);
      } else {
        state.expanded.push(target);
        state.collapsed = state.collapsed.filter((n) => n !== target);
      }

      draw();
      changed();
    }
    /** @param {string} parent @param {string} target */
    function include(parent, target) {
      state.preferred = [...new Set([target, parent, ...state.preferred])];
      if (!state.expanded.includes(parent)) state.expanded.push(parent);
      state.collapsed = state.collapsed.filter((id) => id !== parent);
    }

    /** @param {string | null} id */
    function inspectMap(id) {
      const previous = state.inspected;
      const panel = $('main-panel');
      if (id)
        state.inspectionOrigin = {
          scroll: panel.scrollTop,
          list: !!document.activeElement.closest('#connection-list'),
        };
      const edge = index.eligible(state.filters).connections.find((e) => e.id === id);
      const detail = $('active-relationship');
      showDetail(edge);
      map.select(state.inspected);
      connections();
      if (edge) {
        detail.focus({ preventScroll: true });
        if (state.inspectionOrigin.list || detail.offsetHeight > panel.clientHeight)
          detail.scrollIntoView({ block: 'start' });
        else
          (detail.querySelector('.inline-pin button') || detail).scrollIntoView({
            block: 'nearest',
          });
      } else {
        const selector = state.inspectionOrigin?.list
          ? '#connection-list .connection'
          : '#network-map .map-verb';
        const from = [...document.querySelectorAll(selector)].find(
          (el) => el.getAttribute('data-edge') === previous,
        );
        const control =
          from?.querySelector('[data-action="inspect"]') ||
          from ||
          $('network-map').querySelector('.map-stage');
        if (state.inspectionOrigin) panel.scrollTop = state.inspectionOrigin.scroll;
        state.inspectionOrigin = null;
        /** @type {HTMLElement} */ (control || $('selection-title')).focus({ preventScroll: true });
      }
      changed();
    }
    /** @param {string | null} id */
    function inspect(id) {
      if (onMap) return inspectMap(id);
      if (!id) {
        const row = [...$('connection-list').querySelectorAll('.connection')].find(
          (el) => el.getAttribute('data-edge') === state.inspected,
        );
        /** @type {HTMLElement} */ (
          row?.querySelector('[data-action="inspect"]') || $('connections-panel').firstElementChild
        ).focus();
      } else {
        const parent = selected() || state.seed;
        const edge = index
          .eligible(state.filters)
          .adjacent.get(parent)
          ?.find((e) => e.id === id);
        if (edge) {
          const target = edge.from === parent ? edge.to : edge.from;
          if (!visible.depth.has(target)) include(parent, target);
        }
      }
      state.inspected = id;
      draw();
      changed();
      if (id) {
        $('active-relationship').focus({ preventScroll: true });
        $('active-relationship').scrollIntoView({ block: 'start' });
      }
    }
    $('active-relationship').addEventListener('keydown', (event) => {
      if (onMap && event.key === 'Escape') inspect(null);
    });
    /** @param {string} id */
    function focus(id) {
      follow({ view: 'graph', id }, { focus: true });
    }

    LibraryGraphControls.bindFilters((patch) => {
      if (patch) Object.assign(state.filters, patch);
      else state.filters = {};
      draw();
      changed(true);
    });
    for (const [id, delta] of /** @type {const} */ ([
      ['hop-less', -1],
      ['hop-more', 1],
    ]))
      $(id).addEventListener('click', () => {
        state.hops = Math.max(0, state.hops + delta);
        draw();
        changed();
      });
    $('cross-links').addEventListener('change', () => {
      state.cross = $('cross-links').checked;
      draw();
      changed();
    });
    $('graph-reset').addEventListener('click', () => {
      setState({
        hops: 1,
        expanded: [],
        collapsed: [],
        preferred: [],
        extra: 0,
        inspected: null,
        full: false,
        positions: {},
        camera: null,
      });
      draw();
      changed();
    });
    function overview() {
      if (onMap && route().map === 'all') map.fit();
      else navigate({ view: 'graph', map: 'all', id: selected() });
    }
    $('whole-map').addEventListener('click', overview);
    $('show-neighbours').addEventListener('click', () => {
      state.extra += 8;
      draw();
      changed();
    });
    $('camera-controls').addEventListener('click', (event) => {
      const control = /** @type {Element} */ (event.target).closest('button');
      if (!network || !control || control.id === 'graph-fit') return;
      const position = network.getViewPosition(),
        scale = network.getScale();
      if (control.dataset.zoom)
        network.moveTo({
          position,
          scale: Math.max(0.03, Math.min(5, scale * Number(control.dataset.zoom))),
        });
      else {
        const dir = control.dataset.pan;
        position.x += ((Number(dir === 'right') - Number(dir === 'left')) * 90) / scale;
        position.y += ((Number(dir === 'down') - Number(dir === 'up')) * 90) / scale;
        network.moveTo({ position, scale });
      }
      changed();
    });
    function fit() {
      network.fit({ animation: false });
      state.fitScale = network.getScale();
    }
    $('graph-fit').addEventListener('click', () => {
      if (network) fit();
      changed();
    });
    /** @param {boolean} full */
    function changeMode(full) {
      if (full ? state.full : state.branches) return;
      if (
        full &&
        index.records.length > 100 &&
        !confirm(
          `Start Live network for this snapshot of ${index.records.length} records? Large graphs may be slower.`,
        )
      )
        return;
      if (onMap) layouts[state.full ? 'live' : 'map'] = map.snapshot();
      const seed = selected() || state.seed;
      const cached = !full && layouts.focused;
      const reuse = cached && cached.seed === seed;
      setState({
        full,
        branches: !full,
        seed,
        ...(seed !== state.seed ? { hops: 1, expanded: [], collapsed: [], preferred: [] } : {}),
        positions: reuse
          ? LibraryLayout.scalePositions(cached.positions, state.spacing / cached.spacing, seed)
          : {},
        camera: reuse ? cached.camera : null,
        mapOpen: full ? layouts.live : null,
        fitScale: reuse ? cached.fitScale : null,
      });
      if (full) delete layouts.live;
      draw();
      changed();
    }
    $('full-graph').addEventListener('click', () => changeMode(true));
    $('focused-graph').addEventListener('click', () => changeMode(false));
    $('continuous-graph').addEventListener('click', () => {
      if (onMap && !state.full) return;
      if (state.full) layouts.live = map.snapshot();
      setState({
        full: false,
        branches: false,
        seed: selected(),
        inspected: null,
        mapOpen: layouts.map,
      });
      draw();
      changed();
    });
    $('layout-toggle').addEventListener('click', () => {
      if (state.full) state.live = !state.live;
      else state.focusedLive = !state.focusedLive;
      syncMotion();
      changed();
    });
    $('node-spacing').addEventListener('input', () => {
      const spacing = Number($('node-spacing').value);
      if (!state.full && !liveLayout()) {
        savePositions();
        positions = LibraryLayout.scalePositions(positions, spacing / state.spacing, state.seed);
        // Apply the scaled positions directly, retaining manual placements and the
        // camera. Reading old canvas positions or fitting here would undo the change.
        restoredPositions = true;
        state.spacing = spacing;
        draw();
      } else {
        state.spacing = spacing;
        syncMotion();
      }
      changed();
    });
    document.addEventListener('visibilitychange', syncMotion);
    reducedMotion.addEventListener('change', () => {
      if (reducedMotion.matches) state.live = state.focusedLive = false;
      syncMotion();
      changed();
    });
    return {
      draw,
      showIdle,
      idleFrame,
      leaveIdle,
      setActive,
      focus,
      get onMap() {
        return onMap;
      },
      getState,
      setState,
      get full() {
        return state.full;
      },
      get filters() {
        return state.filters;
      },
      get seed() {
        return state.seed;
      },
      get network() {
        return network;
      },
      get visible() {
        return visible;
      },
    };
  }
  return { create };
})();
