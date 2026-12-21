/* The map and its text equivalents share one selection and one inspector. */
const LibraryMap = (() => {
  const { element, paged, routeLink, details, byId: $ } = LibraryDOM;
  const multiple = 'More than one connection. Inspect each arrow for its own evidence.';
  /** @param {number} n @param {string} noun */
  const counted = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');
  /**
   * @param {HTMLElement} body
   * @param {LibrarySnapshot} model
   * @param {NamedMap} tree
   * @param {LibraryEdge} edge
   */
  function appendEdge(body, model, tree, edge) {
    const claim = model.claims[edge.id],
      pin = claim?.evidence?.[0];
    const sentence =
      LibraryMapLabels.name(tree, edge.from) +
      ' → ' +
      LibraryMapEdges.verb(edge) +
      ' → ' +
      LibraryMapLabels.name(tree, edge.to);
    body.append(
      element('strong', sentence),
      element('small', LibraryConnections.description(edge)),
    );
    if (pin) body.append(element('blockquote', pin.quote));
    if (claim?.rationale || edge.reason) body.append(element('p', claim?.rationale || edge.reason));
  }

  /**
   * @param {HTMLElement} body
   * @param {LibrarySnapshot} model
   * @param {LibraryRecord} record
   * @param {string} description
   * @param {LibraryEdge[]} related
   */
  function appendRecord(body, model, record, description, related) {
    body.append(element('strong', record.title), element('small', description));
    const note = model.bodies[record.body];
    let text = note?.text;
    if (record.role === 'note' && note?.html?.[record.format]) {
      // Use only text from the same allowlisted projection as the reader.
      const template = element('template');
      template.innerHTML = note.html[record.format];
      text = template.content.querySelector('p')?.textContent || text;
    }
    body.append(
      element(
        'p',
        text ||
          (related.length > 1
            ? multiple
            : 'Follow a name to read a preview. Inspect an arrow to see its source.'),
      ),
    );
  }

  /**
   * @param {LibrarySnapshot} model
   * @param {NamedMap} tree
   * @param {LibraryRoute} selection
   * @param {EligibleGraph} filtered
   * @param {Map<string,LibraryEdge>} edges
   * @param {string} via
   */
  function createPreview(model, tree, selection, filtered, edges, via) {
    const neighbours = filtered.adjacent.get(selection.id) || [];
    const sheet = $('map-sheet');
    sheet.hidden = false;
    const body = $('map-peek');
    const shown = $('graph-note').hidden ? null : tree.byId.get(selection.id);
    /** @param {string} id */
    const between = (id) => neighbours.filter((e) => e.from === id || e.to === id);
    const linked = via && via !== selection.id ? between(via) : [];
    /** @param {MapItem} item */
    function show(item) {
      if (!$('active-relationship').hidden) return;
      if (shown) {
        const meta = $('graph-record-meta');
        const description = LibraryGraphNote.description(shown, neighbours.length, tree);
        if (meta.textContent !== description) meta.textContent = description;
      }
      const record = tree.byId.get(item?.record || selection.id);
      const related = item?.record && item.record !== selection.id ? between(item.record) : linked;
      const edge =
        edges.get(item?.edge) ||
        (record?.role === 'entity' && related.length === 1 ? related[0] : null);
      body.classList.toggle('preview-arrow', !!item?.edge);
      body.classList.toggle(
        'preview-trail',
        !!edge && !item?.edge && (!item?.record || item.record === selection.id),
      );
      body.replaceChildren();

      if (edge) appendEdge(body, model, tree, edge);
      else if (record) {
        if (record === shown) {
          if (record.role === 'entity' && related.length > 1) body.append(element('p', multiple));
          return;
        }
        appendRecord(
          body,
          model,
          record,
          LibraryGraphNote.description(record, filtered.adjacent.get(record.id)?.length || 0, tree),
          related,
        );
      } else
        body.append(
          element(
            'p',
            'Zoom in for names and relationships. Drag to pan or select any mark to follow it.',
          ),
        );
    }
    return show;
  }

  /** @param {HTMLElement} content @param {boolean} moving */
  function createStage(content, moving) {
    const stage = element('div', undefined, 'map-stage');
    stage.setAttribute('role', 'group');
    stage.setAttribute(
      'aria-label',
      'Knowledge graph. Arrow keys pan, plus and minus zoom, and Home fits the graph.',
    );
    stage.tabIndex = 0;
    const legend = element('div', undefined, 'map-legend');
    if (moving)
      legend.append(element('span', 'Live network · Drag a record to move it', 'map-info'));
    legend.append(
      element('span', 'Entity', 'map-entity-key'),
      element('span', 'Note', 'map-note-key'),
      element('span', 'Claim', 'map-claim-key'),
      element('span', 'Navigation', 'map-link-key'),
    );
    content.append(stage, legend);
    return { stage, legend };
  }

  /** @param {LibraryIndex} index @param {MapActions} actions */
  function create(index, { navigate, relationship, inspect, moved, onFrame, fit }) {
    const panel = $('network-map');
    const base = LibraryMapBase.create();
    /** @type {NamedMap} */
    let tree;
    /** @type {LibraryNode[]} */
    let source;
    /** @type {ReturnType<typeof LibraryMapScene.create>} */
    let scene;
    const guides = LibraryMapGuides.create(index, (priorities) => {
      tree.priorities = priorities;
      scene?.relabel();
    });
    /** @type {LibraryRoute & {via?:string}} */
    let lastSelection;
    /** @type {MapPose} */
    let picked;
    /** @type {()=>void} */
    let preview;
    /** @type {Parameters<typeof render>} */
    let pending;
    /** @type {()=>void} */
    let cancel;
    /** @type {LiveNetwork} */
    let live;
    /** @type {MapPose} */
    let emptyPose;
    /** @type {MapMotion} */
    let motion = [false, 100, null];
    /** @returns {MapPose | null} */
    function snapshot() {
      if (!scene) return emptyPose || null;
      const bundles = [...panel.querySelectorAll('details[data-bundle][open]')].map((d) =>
        d.getAttribute('data-bundle'),
      );
      return {
        ...scene.snapshot(),
        bundles,
        id: lastSelection.id,
        via: lastSelection.via,
        live: live?.snapshot(),
      };
    }
    function stop() {
      guides.stop();
      pending = null;
      emptyPose = null;
      scene?.stop();
      scene = null;
      live?.stop();
      live = null;
    }
    /** @param {LibraryRoute} destination */
    function follow(destination) {
      if (lastSelection && destination.id === lastSelection.id && !lastSelection.map) {
        if (!$('active-relationship').hidden) inspect(null);
        LibraryGraphNote.reveal();
        return;
      }
      if (scene && (!destination.id || scene.contains(destination.id)))
        picked = { ...snapshot(), via: lastSelection.id };
      navigate(destination);
    }
    function prepareLayout() {
      if (source !== index.nodes) {
        cancel?.();
        stop();
        source = index.nodes;
        tree = picked = lastSelection = null;
        cancel = LibraryMapWorker.prepare(index, (layout) => {
          tree = {
            ...layout,
            qualifiers: LibraryMapLabels.qualifiers(layout.byId),
            priorities: new Map(),
          };
          cancel = null;
          // A filter, a new selection, Library or Idle can supersede the
          // original request while layout runs. Mount only the latest view.
          if (!pending) return;
          const request = pending;
          const focus = document.activeElement === $('selection-title');
          render(...request);
          if (focus) {
            const target =
              panel.querySelector('.map-landmark[aria-current="true"]') ||
              panel.querySelector('.map-stage');
            if (target instanceof HTMLElement) target.focus({ preventScroll: true });
          }
          moved();
        });
      }
    }

    /** @param {HTMLElement} content @param {string} inspected */
    function showLoading(content, inspected) {
      content.setAttribute('aria-busy', 'true');
      content.replaceChildren(
        element('p', 'Laying out ' + counted(index.nodes.length, 'record') + '…', 'map-loading'),
      );
      $('map-browse').replaceChildren();
      $('map-zoom').replaceChildren();
      $('map-sheet').hidden = !inspected;
    }

    /**
     * @param {LibraryRoute} selection
     * @param {MapPose} saved
     * @param {boolean} moving
     */
    function restorePose(selection, saved, moving) {
      const previous = snapshot();
      if (moving && saved && saved.id !== selection.id) saved = { live: saved.live };
      const restored = saved?.live;
      const same = lastSelection?.id === selection.id && lastSelection?.map === selection.map;
      saved ??= picked ?? (same && moving === !!previous?.live ? previous : null);
      emptyPose = null;
      picked = null;
      lastSelection = { ...selection, via: saved?.via };
      pending = null;
      scene?.stop();
      scene = null;
      return { previous, saved, restored };
    }

    /**
     * @param {HTMLElement} content
     * @param {boolean} moving
     * @param {MapPose} saved
     */
    function showEmpty(content, moving, saved) {
      stop();
      if (moving) emptyPose = saved;
      content.append(
        element(
          'p',
          index.nodes.length
            ? 'No records match the current filters.'
            : 'This snapshot has no records.',
        ),
      );
    }

    /**
     * @param {boolean} moving
     * @param {LivePositions} restored
     * @param {MapPose} previous
     * @param {EligibleGraph} filtered
     * @param {LibraryFilters} liveFilters
     */
    function syncSimulation(moving, restored, previous, filtered, liveFilters) {
      // A selection or inspection can keep the running solver. A different
      // projection needs new springs. History restores its exact saved pose.
      if (!moving || restored || live?.points !== base.points) {
        live?.stop();
        const seed = restored || (previous?.live && { ...previous.live, settled: false });
        live = moving
          ? LibraryLive.create(tree, base.points, filtered.connections, seed, liveFilters)
          : null;
      }
    }

    /** @param {EligibleGraph} filtered @param {MapPose} saved */
    function browse(filtered, saved) {
      const all = $('map-browse');
      // The complete, paged text alternative is independent of visual grouping.
      const list = details('Browse all connections', !!saved?.bundles?.length);
      const totals = element(
        'span',
        counted(filtered.nodes.length, 'record') +
          ' · ' +
          counted(filtered.connections.length, 'connection'),
        'map-summary',
      );
      list.firstElementChild.append(totals);
      all.append(list);
      const load = () => {
        if (!list.open || list.childElementCount > 1) return;
        const { groups, bundles } = LibraryMapModel.project(
          tree,
          'all',
          filtered.nodes,
          filtered.connections,
        );
        const titles = new Map(groups.map((g) => [g.key, g.title]));
        if (!bundles.length) list.append(element('p', 'No connections match the current filters.'));
        for (const bundle of bundles) {
          const [a, b] = bundle.ends;
          const title = a === b ? 'Within ' + titles.get(a) : titles.get(a) + ' ↔ ' + titles.get(b);
          const group = details(title + ' · ' + counted(bundle.edges.length, 'connection'));
          group.dataset.bundle = JSON.stringify(bundle.ends);
          group.open = !!saved?.bundles?.includes(group.dataset.bundle);
          group.addEventListener('toggle', () => {
            if (group.open && group.childElementCount === 1)
              paged(group, bundle.edges, relationship, { size: 20 });
          });
          list.append(group);
        }
      };
      list.addEventListener('toggle', load);
      load();
    }

    /**
     * @param {LibraryRoute} selection
     * @param {EligibleGraph} filtered
     * @param {string} inspected
     * @param {MapPose | null} saved
     * @param {LibraryFilters | null} liveFilters
     * @param {MapSelection | null} focus
     */
    function render(selection, filtered, inspected, saved, liveFilters, focus) {
      const moving = !!liveFilters;
      guides.configure();
      prepareLayout();
      const content = $('map-contents');
      if (!tree) {
        pending = [selection, filtered, inspected, saved, liveFilters, focus];

        showLoading(content, inspected);
        return;
      }
      content.removeAttribute('aria-busy');
      const pose = restorePose(selection, saved, moving);
      saved = pose.saved;
      // Legacy region links still open directly on the requested area.
      const region = tree.regions.get(selection.map || 'all');
      content.replaceChildren();
      $('map-browse').replaceChildren();
      $('map-zoom').replaceChildren();
      $('map-sheet').hidden = true;
      if (!region) {
        stop();
        content.append(
          element('p', 'This area is unavailable.'),
          routeLink('Return to overview', { view: 'graph', map: 'all' }, navigate),
        );
        return;
      }
      if (!filtered.nodes.length && !tree.byId.has(selection.id)) {
        showEmpty(content, moving, saved);
        return;
      }
      const { stage, legend } = createStage(content, moving);
      const edges = base.prepare(tree, filtered, selection.id, moving);
      guides.prepare(base.points, filtered.connections, selection.id);
      if (base.sampled) legend.append(element('span', 'Background lines sampled', 'map-info'));

      syncSimulation(moving, pose.restored, pose.previous, filtered, liveFilters);
      const show = createPreview(index.model, tree, selection, filtered, edges, saved?.via);
      preview = () => show(null);
      preview();
      scene = LibraryMapScene.create(stage, $('map-zoom'), {
        base,
        live,
        tree,
        filtered,
        region,
        selected: selection.id,
        selection: focus,
        navigate: follow,
        inspect,
        preview: show,
        moved,
        onFrame,
        fit,
        start: saved ? null : pose.previous?.camera,
        saved,
        inspected,
      });
      live?.update(...motion);
      if (!selection.map && selection.id) return;

      browse(filtered, saved);
    }
    return {
      render,
      snapshot,
      follow,
      stop,
      /** @param {MapMotion} next */
      syncMotion(...next) {
        motion = next;
        live?.update(...motion);
      },
      fit: () => scene?.fit(),
      /** @param {string} id */
      select(id) {
        if (pending) {
          pending[2] = id;
          $('map-sheet').hidden = !id;
        }
        scene?.select(id);
        $('map-preview').hidden = !!id;
        if (!pending && !id) preview?.();
      },
    };
  }
  return { create };
})();
