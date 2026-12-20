/* Two map layouts share a camera and renderer. Branch and Idle use vis. */
const LibraryGraph = (() => {
  const { element, button, link, paged } = LibraryDOM;
  function create(index, { navigate, changed, selected, route, citation, placeContext }) {
    const $ = (id) => document.getElementById(id),
      styles = LibraryGraphStyle.create(index.model.palette),
      reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    let network = null,
      motion,
      active = false,
      ambient = false,
      manualScene = true,
      onMap = false,
      layoutSource = index.nodes,
      layouts = {},
      nodeSet,
      edgeSet,
      state = {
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
      },
      positions = {},
      lastSeed = null,
      visible = null,
      restoredPositions = false;
    const map = LibraryMap.create(index, {
      navigate,
      relationship,
      inspect,
      fit: overview,
      moved: () => {
        if (active && onMap) changed();
      },
      onFrame: (nodes, edges) => {
        if (!state.full) visible = { nodes, edges };
      },
    });
    function description(e) {
      return e.navigation ? 'Saved navigation' : 'Claim · ' + e.status + ' · ' + e.origin;
    }
    function relationship(e, expanded = false) {
      const row = element('div', undefined, 'relationship-detail');
      const verb = LibraryMapEdges.verb(e);
      row.append(
        link(index.byId.get(e.from), 'library', navigate),
        element('strong', ' → ' + verb + ' → '),
        link(index.byId.get(e.to), 'library', navigate),
        element('small', description(e)),
      );
      if (e.reason) row.append(element('p', e.reason));
      if (e.revision)
        row.append(
          LibraryDOM.routeLink(
            'Open source note',
            { view: 'library', id: e.from, revision: e.revision },
            navigate,
          ),
        );
      const claim = index.model.claims[e.id];
      const pins = claim?.evidence || [];
      const inline = onMap && expanded;
      const first = inline && pins.length ? citation(pins[0], { inline: true }) : null;
      if (first) row.append(first.querySelector('blockquote'));
      if (claim?.rationale) row.append(element('p', claim.rationale));
      for (const account of claim?.evidence_accounts || [])
        LibraryDOM.field(row, 'Evidence qualification', JSON.stringify(account));
      if (first) row.append(first);
      const more = inline ? pins.slice(1) : pins;
      if (more.length) {
        const title = inline ? 'More evidence' : 'Evidence';
        const sources = LibraryDOM.details(title + ' (' + more.length + ')', expanded && !inline);
        row.append(sources);
        for (const pin of more)
          sources.append(citation(pin, { expanded: expanded && pin === pins[0] }));
      }
      return row;
    }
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
      $('claim-status').value = state.filters.status || 'all';
      $('claim-origin').value = state.filters.origin || 'all';
      $('claim-theme').value = state.filters.theme || '';
      $('claim-kind').value = state.filters.kind || '';
      $('graph-type').value = state.filters.type || '';
      $('cross-links').checked = state.cross;
      $('note-links').checked = state.filters.showNotes !== false;
      $('note-links').disabled = state.filters.status === 'Accepted';
      const activeFilters = [
        'claim-status',
        'claim-origin',
        'claim-theme',
        'claim-kind',
        'graph-type',
      ]
        .map((id) => $(id))
        .filter((field) => field.selectedIndex > 0)
        .map((field) => field.selectedOptions[0].textContent);
      if (!$('note-links').checked) activeFilters.push('Associated notes hidden');
      $('clear-filters').hidden = !activeFilters.length;
      document.querySelector('.graph-filters > summary').textContent = activeFilters.length
        ? 'Filters · ' + activeFilters.join(' · ')
        : 'Filters';
      $('node-spacing').value = state.spacing;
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
      $('graph-panel').classList.toggle('map-mode', onMap);
      $('network-map').hidden = !onMap;
      $('depth-controls').hidden = onMap;
      $('graph-layout-controls').hidden = onMap && !state.full;
      $('cross-links').parentElement.hidden = $('graph-reset').hidden = state.full;
      // Motion can be paused without opening the layout disclosure.
      const toggle = $('layout-toggle');
      const before = state.full ? $('map-zoom') : $('cross-links').parentElement;
      if (toggle.nextElementSibling !== before) before.before(toggle);
      $('network-map').setAttribute(
        'aria-label',
        state.full ? 'Live network' : 'Continuous knowledge map',
      );
      $('map-zoom').hidden = !onMap;
      $('continuous-graph').setAttribute('aria-pressed', String(onMap && !state.full));
      $('focused-graph').setAttribute('aria-pressed', String(state.branches));
      $('focused-graph').disabled = !selection.id;
      $('full-graph').setAttribute('aria-pressed', String(state.full));
      placeContext();
      const detail = $('active-relationship');
      if (onMap) {
        $('graph-panel').classList.remove('graph-start');
        $('map-sheet').append(detail);
        const filtered = index.eligible(state.filters);
        if (state.seed !== selection.id) state.inspected = null;
        state.seed = selection.id;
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
        );
        state.mapOpen = null;
        connections();
        sync();
        return;
      }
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
              const centre = positions[state.seed] || { x: 0, y: 0 };
              const radius = (depth * 270 * state.spacing) / 100;
              positions[id] = {
                x: centre.x + Math.cos(angle) * radius,
                y: centre.y + Math.sin(angle) * radius,
              };
            }
          });
        }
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
    function showDetail(edge) {
      const detail = $('active-relationship');
      state.inspected = edge?.id || null;
      detail.hidden = !edge;
      detail.replaceChildren();
      if (edge) {
        const clear = button(onMap ? '×' : 'Clear selection', () => inspect(null));
        if (onMap) {
          clear.title = 'Close inspection (Escape)';
          clear.setAttribute('aria-label', 'Clear selection');
        }
        detail.append(relationship(edge, true), clear);
      }
    }
    function renderNetwork(scene, layout, id, highlighted = null) {
      const style = ambient ? styles.idle : styles.manual;
      const visualNodes = scene.nodes.map((n) => ({ ...style.node(n, id), ...layout[n.id] }));
      const visualEdges = scene.edges.map((e) => style.edge(e, highlighted));
      if (!ambient) {
        const chosen = scene.edges.find((e) => e.id === highlighted);
        labels.prepare(scene.nodes, id, state.seed, chosen, scene.edges);
        for (const node of visualNodes) {
          node.label = ' ';
          if (chosen && [chosen.from, chosen.to].includes(node.id)) node.borderWidth = 4;
        }
        for (const edge of visualEdges) {
          edge.label = ' ';
          if (chosen) {
            edge.color = { ...edge.color, opacity: edge.id === chosen.id ? 1 : 0.22 };
            if (edge.id === chosen.id) edge.width = 4;
          }
        }
      }
      if (!network) {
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
          if (id) navigate({ view: 'graph', id });
          else if (params.edges.length) inspect(params.edges[0]);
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
      const wanted = new Set(visualNodes.map((n) => n.id));
      nodeSet.remove(nodeSet.getIds().filter((id) => !wanted.has(id)));
      nodeSet.update(visualNodes);
      const wantedEdges = new Set(visualEdges.map((e) => e.id));
      edgeSet.remove(edgeSet.getIds().filter((id) => !wantedEdges.has(id)));
      edgeSet.update(visualEdges);
      if (ambient) network.unselectAll();
      else if (id && wanted.has(id)) network.selectNodes([id], false);
    }
    function idleFrame(scene, opacity, focus, highlighted = null) {
      nodeSet.update(
        scene.nodes.map((n) => styles.idle.frameNode(n.id, opacity(n.id), focus(n.id))),
      );
      edgeSet.update(scene.edges.map((e) => styles.idle.frameEdge(e, opacity, highlighted)));
    }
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
      const parent = $('connection-list');
      const previous = document.activeElement.closest('#connection-list [data-action]');
      const previousId = previous?.closest('.connection')?.dataset.edge || state.inspected;
      parent.replaceChildren();
      const id = selected() || state.seed,
        edges = index.eligible(state.filters).adjacent.get(id) || [];
      $('connections-panel').firstElementChild.textContent = 'Connections (' + edges.length + ')';
      const visibleIDs = !onMap && new Set(visible?.nodes.map((n) => n.id));
      paged(
        parent,
        edges,
        (e) => {
          const target = e.from === id ? e.to : e.from,
            record = index.byId.get(target),
            row = element('div', undefined, 'connection');
          row.dataset.edge = e.id;
          const direction = e.from === id ? 'Outgoing → ' : 'Incoming ← ';
          row.append(
            element('small', direction + e.label.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()),
            link(record, 'graph', onMap ? map.follow : navigate),
            element('small', description(e)),
          );
          if (e.id === state.inspected) row.classList.add('active-record');
          const inspectButton = button('Inspect', () => inspect(e.id));
          inspectButton.dataset.action = 'inspect';
          row.append(inspectButton);
          if (onMap) return row;
          row.append(button('Focus', () => focus(target)));
          const expanded =
            !state.collapsed.includes(target) &&
            (state.expanded.includes(target) || visible.depth.get(target) < state.hops);
          if (visibleIDs.has(target))
            row.append(
              button(expanded ? 'Collapse' : 'Expand', () => {
                if (expanded) {
                  state.expanded = state.expanded.filter((n) => n !== target);
                  state.collapsed.push(target);
                } else {
                  state.expanded.push(target);
                  state.collapsed = state.collapsed.filter((n) => n !== target);
                }
                draw();
                changed();
              }),
            );
          else
            row.append(
              button('Include', () => {
                include(id, target);
                draw();
                changed();
              }),
            );
          row.lastElementChild.dataset.action = 'branch';
          return row;
        },
        {
          size: 100,
          initialPage: Math.floor(edges.findIndex((e) => e.id === previousId) / 100),
          empty:
            !id && visible?.edges.length
              ? visible.edges.length +
                ' connections in the network. Select a record to list its connections.'
              : emptyMessage(id),
        },
      );
      if (previous) {
        const row = [...parent.querySelectorAll('.connection')].find(
          (el) => el.dataset.edge === previousId,
        );
        row
          ?.querySelector('[data-action="' + previous.dataset.action + '"]')
          ?.focus({ preventScroll: true });
      }
    }
    function include(parent, target) {
      state.preferred = [...new Set([target, parent, ...state.preferred])];
      if (!state.expanded.includes(parent)) state.expanded.push(parent);
      state.collapsed = state.collapsed.filter((id) => id !== parent);
    }
    function inspect(id) {
      if (onMap) {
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
            (el) => el.dataset.edge === previous,
          );
          const control =
            from?.querySelector('[data-action="inspect"]') ||
            from ||
            $('network-map').querySelector('.map-stage');
          if (state.inspectionOrigin) panel.scrollTop = state.inspectionOrigin.scroll;
          state.inspectionOrigin = null;
          (control || $('selection-title')).focus({ preventScroll: true });
        }
        changed();
        return;
      }
      if (!id) {
        const row = [...$('connection-list').querySelectorAll('.connection')].find(
          (el) => el.dataset.edge === state.inspected,
        );
        (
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
    function focus(id) {
      navigate({ view: 'graph', id }, { focus: true });
    }
    for (const [id, key] of [
      ['claim-status', 'status'],
      ['claim-origin', 'origin'],
      ['claim-theme', 'theme'],
      ['claim-kind', 'kind'],
      ['graph-type', 'type'],
    ]) {
      $(id).addEventListener('change', () => {
        state.filters[key] = $(id).value;
        draw();
        changed(true);
      });
    }
    $('clear-filters').addEventListener('click', () => {
      state.filters = {};
      draw();
      changed(true);
      document.querySelector('.graph-filters > summary').focus();
    });
    $('note-links').addEventListener('change', () => {
      state.filters.showNotes = $('note-links').checked;
      draw();
      changed(true);
    });
    for (const [id, delta] of [
      ['hop-less', -1],
      ['hop-more', 1],
    ])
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
      const control = event.target.closest('button');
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
        position.x += (((dir === 'right') - (dir === 'left')) * 90) / scale;
        position.y += (((dir === 'down') - (dir === 'up')) * 90) / scale;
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
