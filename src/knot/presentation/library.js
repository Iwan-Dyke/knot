/* Offline shell: shared selection, fragment routes and session-only navigation state. */
(() => {
  const { element, link, byId: $ } = LibraryDOM;
  /** @type {LibrarySnapshot} */
  const model = JSON.parse($('library-data').textContent);
  const index = LibraryModel.create(model);
  $('knowledge-search').value = model.initial_search || '';
  /** @type {string[]} */
  let recent = [];
  /** @type {IdleController} */
  let idle;
  /** @type {ReturnType<typeof LibraryAuthoring.create>} */
  let authoring;
  /** @type {LibraryNavigationController} */
  let navigation;
  /** @type {ReadingOptions} */
  let reading = {};
  /** @type {number} */
  let navigationScroll;
  /** @type {Record<string,number>} */
  let scrolls = { library: 0, graph: 0 };

  let readerKey = '',
    panelScroll = 0;
  /** @type {Navigate} */
  const navigate = (...args) => navigation.navigate(...args);
  const save = () => navigation.save();
  const scrollPanel = () =>
    document.body.classList.contains('folder-view')
      ? document.querySelector('.workspace')
      : $('main-panel');

  const search = LibrarySearch.create(index, () => navigation.selection, choose, save);
  const reader = LibraryReader.create(index, navigate, search.setCollection);
  const graph = LibraryGraph.create(index, {
    navigate,
    route: () => navigation.selection,
    citation: reader.citation,
    placeContext,
    selected: () => navigation.selection.id,
    changed: (filtersChanged = false) => {
      if (idle?.active) return;
      save();
      if (!filtersChanged) return;
      const selection = navigation.selection;
      reader.renderContext($('context-content'), selection.id, graph.filters, selection.revision);
    },
  });
  function readingState() {
    const article = /** @type {HTMLElement | null} */ (
      $('reader-panel').querySelector('.reader-content')
    );
    return {
      size: article?.style.fontSize,
      raw: article?.dataset.raw === 'true',
      open: [...$('reader-panel').querySelectorAll('details')].map((d) => d.open),
    };
  }
  /** @returns {LibrarySessionState} */
  function state(includeRecents = false) {
    const selection = navigation.selection;
    return {
      selection: { ...selection },
      ...(includeRecents ? { recent: [...recent] } : {}),
      graph: graph.getState(),

      ...search.capture(),
      reading: selection.view === 'library' ? readingState() : reading,
      panelScroll: $('context-panel').scrollTop,
      navigationScroll: $('navigation-panel').scrollTop,
      scrolls: { ...scrolls, [selection.view]: scrollPanel().scrollTop },
    };
  }
  /** @param {LibrarySessionState} saved */
  function applyState(saved) {
    graph.setState(saved.graph);

    search.apply(saved);
    scrolls = saved.scrolls;
    reading = saved.reading;
    panelScroll = saved.panelScroll;
    navigationScroll = saved.navigationScroll;
    if (saved.recent) recent = [...saved.recent];
  }
  /** @param {LibraryRecord} record */
  function choose(record) {
    const selection = navigation.selection;
    navigate(
      { view: selection.view, id: record.id },
      {
        focus: selection.view === 'graph' && !graph.full,
      },
    );
  }
  function renderRecents() {
    const selection = navigation.selection;
    $('recent-list').replaceChildren();
    for (const id of recent) {
      const record = index.byId.get(id);
      if (record) {
        const row = element('div');
        row.append(link(record, selection.view, navigate));
        $('recent-list').append(row);
      }
    }
  }
  const wide = matchMedia('(min-width: 1151px)');
  const narrow = matchMedia('(max-width: 700px)');
  function placeContext() {
    const side = navigation.selection.view === 'graph' && !graph.onMap && wide.matches;
    $('return-graph').hidden = side;
    const compact = narrow.matches && graph.onMap && navigation.selection.view === 'graph';
    const actions = document.querySelector(
      compact ? '.mobile-tools' : '#selection-bar .button-row',
    );
    if ($('read-selection').parentElement !== actions) {
      if (compact) actions.append($('read-selection'), $('jump-context'));
      else {
        actions.prepend($('read-selection'));
        $('explore-selection').after($('jump-context'));
      }
    }
    const container = side ? document.querySelector('.workspace') : $('main-panel');
    if ($('context-panel').parentElement !== container) container.append($('context-panel'));
    $('jump-context').hidden = !index.byId.has(navigation.selection.id) || side;
  }
  wide.addEventListener('change', placeContext);
  narrow.addEventListener('change', placeContext);
  /** @param {LibraryRoute} selection */
  function renderHeader(selection) {
    const record = index.byId.get(selection.id),
      source = model.sources[selection.revision || selection.id];
    const library = selection.view === 'library';
    document.body.classList.toggle('reading-view', library && !!selection.id);
    document.body.classList.toggle('no-context', !record);
    $('investigation').hidden = library || !record;
    $('jump-context').textContent = library ? 'Evidence & links' : 'Connections';
    if (library) placeContext();
    $('view-graph').setAttribute('aria-pressed', String(selection.view === 'graph'));
    $('view-library').setAttribute('aria-pressed', String(selection.view === 'library'));
    $('graph-panel').hidden = selection.view !== 'graph';
    $('reader-panel').hidden = selection.view !== 'library';
    $('folder-path').hidden = selection.view !== 'library' || !(selection.id || selection.folder);
    graph.setActive(selection.view === 'graph');
    $('selection-title').textContent =
      source?.title ||
      record?.title ||
      (selection.id
        ? 'Not included in this snapshot'
        : selection.view === 'graph'
          ? 'Knowledge graph'
          : 'Knowledge Library');
    $('selection-type').textContent = source
      ? 'Pinned evidence'
      : record
        ? record.role === 'note'
          ? 'Note'
          : record.entityTypes.join(' · ')
        : '';
    $('read-selection').hidden = selection.view !== 'graph' || !record;
    $('explore-selection').hidden = selection.view !== 'library' || !record;
  }

  /** @param {LibraryRoute} selection */
  function renderReader(selection) {
    const key = JSON.stringify(selection);
    if (!selection.id || readerKey !== key) {
      const title = LibraryFolders.render(
        index,
        selection,
        navigate,
        $('folder-path'),
        $('reader-panel'),
      );
      if (selection.id) {
        reader.render($('reader-panel'), selection.id, selection.revision, reading);
        $('reader-panel')
          .querySelectorAll('details')
          .forEach((d, i) => {
            d.open = !!reading.open?.[i];
          });
      } else $('selection-title').textContent = title;
      readerKey = key;
    }
  }

  function render() {
    const selection = navigation.selection;
    authoring?.update();
    const isIdle = selection.view === 'idle';
    document.body.classList.toggle('idle-active', isIdle);
    document.body.classList.toggle('folder-view', selection.view === 'library' && !selection.id);
    $('idle-panel').hidden = !isIdle;
    $('view-idle').setAttribute('aria-pressed', String(isIdle));
    if (isIdle) {
      $('view-graph').setAttribute('aria-pressed', 'false');
      $('view-library').setAttribute('aria-pressed', 'false');
      return;
    }
    if ($('navigation-panel').classList.contains('drawer-open')) {
      $('navigation-panel').classList.remove('drawer-open');
      $('toggle-navigation').setAttribute('aria-expanded', 'false');
    }

    renderHeader(selection);
    renderRecents();
    search.renderResults();
    reader.renderContext(
      $('context-content'),
      selection.id,
      selection.view === 'library' ? {} : graph.filters,
      selection.revision,
    );

    if (selection.view === 'library') renderReader(selection);
    else graph.draw();
    if (navigationScroll !== undefined) {
      $('navigation-panel').scrollTop = navigationScroll;
      navigationScroll = undefined;
    }
    $('context-panel').scrollTop = panelScroll;
    scrollPanel().scrollTop = scrolls[selection.view] || 0;
    performance.mark('knot-view-ready');
  }
  for (const view of ['graph', 'library', 'idle'])
    $('view-' + view).addEventListener('click', () => navigation.switchView(view));
  $('read-selection').addEventListener('click', () => navigation.switchView('library'));
  $('return-graph').addEventListener('click', () => {
    $('main-panel').scrollTop = 0;
    $('jump-context').focus();
  });
  $('jump-context').addEventListener('click', () => {
    const target = $('investigation').hidden
      ? $('context-title')
      : $('connections-panel').firstElementChild;
    if (!$('investigation').hidden) $('connections-panel').open = true;
    if (target instanceof HTMLElement) target.focus({ preventScroll: true });
    target.scrollIntoView({ block: 'start' });
  });
  $('explore-selection').addEventListener('click', () =>
    navigate({ view: 'graph', id: navigation.selection.id }, { focus: true }),
  );
  $('start-search').addEventListener('click', () => {
    if (!$('knowledge-search').getClientRects().length) $('toggle-navigation').click();
    $('knowledge-search').focus();
  });
  document.querySelector('.skip').addEventListener('click', (event) => {
    event.preventDefault();
    $('main-panel').focus();
  });
  $('clear-recents').addEventListener('click', () => {
    recent = [];
    renderRecents();
  });
  $('toggle-navigation').addEventListener('click', () => {
    const open = $('navigation-panel').classList.toggle('drawer-open');
    $('toggle-navigation').setAttribute('aria-expanded', String(open));
    if (open) $('knowledge-search').focus();
  });
  $('navigation-panel').addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && $('navigation-panel').classList.contains('drawer-open')) {
      $('toggle-navigation').click();
      $('toggle-navigation').focus();
    }
  });
  $('context-panel').addEventListener('scroll', () => {
    if (navigation.selection.view === 'graph') {
      panelScroll = $('context-panel').scrollTop;
      save();
    }
  });
  for (const panel of [$('main-panel'), document.querySelector('.workspace')])
    panel.addEventListener(
      'scroll',
      () => {
        if (panel === scrollPanel()) {
          scrolls[navigation.selection.view] = panel.scrollTop;
          save();
        }
      },
      { passive: true },
    );
  /**
   * @param {string} select
   * @param {string} value
   * @param {string} [title]
   */
  const option = (select, value, title) => {
    const o = element('option', title || value);
    o.value = value;
    $(select).append(o);
  };
  function metadata() {
    const selects = /** @type {const} */ (['note-kind', 'claim-kind', 'claim-theme', 'graph-type']);
    for (const id of selects) {
      const value = $(id).value;
      $(id).replaceChildren($(id).firstElementChild);
      $(id).dataset.previous = value;
    }
    for (const kind of [
      ...new Set(Object.values(model.notes).map((n) => n.kind || 'Unspecified')),
    ].sort())
      option('note-kind', kind);
    for (const kind of [...new Set(Object.values(model.claims).map((c) => c.kind))].sort())
      option('claim-kind', kind);
    for (const theme of model.themes) option('claim-theme', theme.id, theme.label);
    for (const type of [...new Set(index.nodes.flatMap((n) => n.entityTypes))].sort())
      option('graph-type', type);
    $('snapshot-time').textContent =
      'Snapshot · ' + new Date(model.manifest.generated_at).toLocaleString();
    $('snapshot-info').textContent =
      `${model.manifest.history} Snapshot ${model.manifest.fingerprint.slice(0, 16)}.`;
    $('collection-counts').textContent =
      `${model.manifest.counts.notes} NOTES · ${model.manifest.counts.entities} ENTITIES · ${model.manifest.counts.claims} CLAIMS`;
    for (const id of selects) {
      const value = $(id).dataset.previous;
      if ([...$(id).options].some((option) => option.value === value)) $(id).value = value;
    }
  }
  metadata();
  idle = LibraryIdle.create(index, graph, {
    exit: () => navigation.exitIdle(),
    read: (card) => navigate({ view: 'library', id: card.sourceId, revision: card.revision }),
  });
  navigation = LibraryNavigation.create(index, graph, {
    idle: () => idle,
    capture: state,
    apply: applyState,
    render,
    resetReader: () => {
      readerKey = '';
    },
    resetScroll: (view) => {
      scrolls[view] = 0;
      panelScroll = 0;
      if (view === 'library') reading = {};
    },
    resumeReading: (saved) => {
      reading = saved.reading;
      navigationScroll = saved.navigationScroll;
      scrolls.library = saved.scrolls.library;
    },
    visit: (id) => {
      if (index.byId.has(id)) recent = [id, ...recent.filter((other) => other !== id)].slice(0, 20);
    },
  });
  if (model.authoring && typeof LibraryAuthoring !== 'undefined') {
    authoring = LibraryAuthoring.create(index, {
      selection: () => navigation.selection,
      refresh: (snapshot, note) => {
        if (idle.active) navigation.switchView('library');
        Object.assign(model, snapshot);
        Object.assign(index, LibraryModel.create(model));
        readerKey = '';
        $('library-tree').replaceChildren();
        search.tree();
        metadata();
        navigate(note ? { view: 'library', id: note } : navigation.selection);
      },
    });
  }
  search.tree();
  navigation.restore();
  performance.mark('knot-library-ready');
  window.knotLibrary = {
    index,
    graph,
    idle,
    navigate,
    get selection() {
      return navigation.selection;
    },
    get recents() {
      return [...recent];
    },
  };
})();
