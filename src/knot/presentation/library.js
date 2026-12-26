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
  /** @type {NoteDirectory} */
  let directory;
  /** @type {FolderState} */
  let savedFolders;
  let listing = { query: '', order: 'title', page: 0, open: false };
  const folders = LibraryTree.create(navigate, save);
  const search = LibrarySearch.create(index, () => navigation.selection, choose, save, folders);
  const reader = LibraryReader.create(index, navigate, (...args) => {
    search.setCollection(...args);
    if (navigation.selection.view === 'library' && narrow.matches) setDrawer(true);
  });
  const questions = LibraryQuestions.create(index, reader, navigate, save);
  const review = LibraryReviewQueue.create(index, reader, navigate, save, refreshSnapshot);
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
      questions: selection.view === 'questions' ? questions.capture() : undefined,
      review: selection.view === 'review' ? review.capture() : undefined,
      ...(includeRecents ? { recent: [...recent] } : {}),
      graph: graph.getState(),

      ...search.capture(),
      folders: folders.capture(),
      listing: { ...listing },
      reading: selection.view === 'library' ? readingState() : reading,
      panelScroll: $('context-panel').scrollTop,
      navigationScroll: $('navigation-panel').scrollTop,
      scrolls: { ...scrolls, [selection.view]: $('main-panel').scrollTop },
    };
  }
  /** @param {LibrarySessionState} saved */
  function applyState(saved) {
    graph.setState(saved.graph);
    questions.restore(saved.questions);
    review.restore(saved.review);

    search.apply(saved);
    savedFolders = saved.selection.view === 'library' ? saved.folders : undefined;
    listing = saved.listing;
    scrolls = saved.scrolls;
    reading = saved.reading;
    panelScroll = saved.panelScroll;
    navigationScroll = saved.navigationScroll;
    if (saved.recent) recent = [...saved.recent];
  }
  /** @param {LibraryRoute} route */
  function choose(route) {
    navigate(route, { focus: route.view === 'graph' && !graph.full });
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
  function placeBack() {
    const back = $('back-selection');
    if (navigation.selection.view === 'library' && navigation.selection.id) {
      if (navigation.selection.pin && !narrow.matches) {
        // A pin can open far below the breadcrumbs. Keep the return action
        // beside the other sticky reader actions while reading the quotation.
        document.querySelector('#selection-bar .button-row').prepend(back);
        return;
      }
      const target = narrow.matches ? document.querySelector('.mobile-tools') : $('library-trail');
      if (target !== back.parentElement) target.append(back);
    } else if (back.parentElement !== $('selection-bar')) $('selection-bar').prepend(back);
  }
  function focusNavigation() {
    folders.show();
    const row = $('folder-tree').querySelector('[tabindex="0"]');
    if (row instanceof HTMLElement && row.clientHeight) row.focus();
    else $('knowledge-search').focus();
  }
  function focusLibrary() {
    const panel = $('main-panel');
    if (!panel.clientHeight) return focusNavigation();
    const title = $('selection-title');
    title.tabIndex = -1;
    // In a narrow reader the title scrolls away, but the graph action stays pinned.
    const bounds = panel.getBoundingClientRect();
    const target = [title, $('explore-selection')].find((item) => {
      const rect = item.getBoundingClientRect();
      return rect.height && rect.top >= bounds.top && rect.bottom <= bounds.bottom;
    });
    (target || panel).focus({ preventScroll: true });
  }
  /** @param {boolean} open */
  function setDrawer(open) {
    const library = navigation.selection.view === 'library';
    const indexView = library && !navigation.selection.id;
    $('navigation-panel').classList.toggle('drawer-open', open);
    document.body.classList.toggle('list-open', indexView && listing.open);
    $('toggle-navigation').setAttribute('aria-expanded', String(open));
    const label = $('toggle-navigation');
    if (indexView) label.textContent = 'Browse folders';
    else if (library) label.textContent = open ? 'Back to reading' : 'Browse notes';
    else label.textContent = 'Find a record';
    $('main-panel').inert = open && library;
    if (open) focusNavigation();
  }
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
  narrow.addEventListener('change', () => {
    if (navigation.selection.view !== 'library') return;
    placeBack();
    setDrawer(false);
    folders.show();
  });
  /** @param {LibraryRoute} selection */
  function renderHeader(selection) {
    const record = index.byId.get(selection.id),
      source = model.sources[selection.revision || selection.id];
    const library = selection.view === 'library';
    const asking = selection.view === 'questions';
    const reviewing = selection.view === 'review';
    document.body.classList.toggle('review-view', reviewing);
    $('view-review').setAttribute('aria-pressed', String(reviewing));
    $('review-panel').hidden = $('review-nav').hidden = !reviewing;
    document.body.classList.toggle('questions-view', asking);
    $('view-questions').setAttribute('aria-pressed', String(asking));
    $('questions-panel').hidden = $('question-nav').hidden = !asking;
    $('navigation-panel').hidden = $('selection-bar').hidden = asking || reviewing;
    document.body.classList.toggle('library-view', library);
    document.body.classList.toggle('reading-view', library && !!selection.id);
    $('index-tools').hidden = !library || !!selection.id;
    document.body.classList.toggle('no-context', !record);
    $('investigation').hidden = library || asking || reviewing || !record;
    $('jump-context').textContent = library ? 'Evidence & links' : 'Connections';
    if (library) placeContext();
    $('view-graph').setAttribute('aria-pressed', String(selection.view === 'graph'));
    $('view-library').setAttribute('aria-pressed', String(selection.view === 'library'));
    $('graph-panel').hidden = selection.view !== 'graph';
    $('reader-panel').hidden = selection.view !== 'library';
    $('library-trail').hidden = !library || !(selection.id || selection.folder);
    placeBack();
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
    directory ??= LibraryDirectory.create(index);
    folders.render(directory, selection, savedFolders);
    savedFolders = undefined;
    const key = JSON.stringify(selection);
    if (!selection.id || readerKey !== key) {
      LibraryFolders.breadcrumbs(directory.path(selection), selection, navigate);
      if (selection.id) {
        reader.render($('reader-panel'), selection.id, selection.revision, {
          ...reading,
          pin: selection.pin,
        });
        $('reader-panel')
          .querySelectorAll('details')
          .forEach((d, i) => {
            d.open = !!reading.open?.[i];
          });
      } else LibraryFolders.listing(index, directory, selection, navigate, listing, save);
      readerKey = key;
    }
  }

  function render() {
    const selection = navigation.selection;
    // A history step can change the question while a native dialog is open.
    if (!$('questions-panel').hidden) questions.dismiss();
    if (!$('review-panel').hidden) review.dismiss();
    authoring?.update();
    const isIdle = selection.view === 'idle';
    document.body.classList.toggle('idle-active', isIdle);
    document.body.classList.toggle('folder-view', selection.view === 'library' && !selection.id);
    $('idle-panel').hidden = !isIdle;
    $('view-idle').setAttribute('aria-pressed', String(isIdle));
    if (isIdle) {
      $('view-graph').setAttribute('aria-pressed', 'false');
      $('view-library').setAttribute('aria-pressed', 'false');
      $('view-questions').setAttribute('aria-pressed', 'false');
      $('view-review').setAttribute('aria-pressed', 'false');
      return;
    }
    setDrawer(false);

    renderHeader(selection);
    if (selection.view === 'questions' || selection.view === 'review') {
      (selection.view === 'questions' ? questions : review).render(selection);
      $('main-panel').scrollTop = scrolls[selection.view] || 0;
      performance.mark('knot-view-ready');
      return;
    }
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
    $('main-panel').scrollTop = scrolls[selection.view] || 0;
    if (selection.pin && reading.raw === undefined) revealPassage();
    performance.mark('knot-view-ready');
  }
  function revealPassage() {
    const passage = $('reader-panel').querySelector('mark.cited-passage');
    if (!passage) return;
    const panel = $('main-panel');
    const bounds = panel.getBoundingClientRect();
    const mark = passage.getBoundingClientRect();
    const header =
      $('selection-bar').getBoundingClientRect().height ||
      document.querySelector('#selection-bar .button-row').getBoundingClientRect().height;
    if (mark.bottom > bounds.bottom || mark.top < bounds.top + header)
      panel.scrollTop += mark.top - bounds.top - header - 32;
  }
  for (const view of ['graph', 'library', 'questions', 'review', 'idle'])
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
    if ($('main-panel').clientHeight) $('main-panel').focus();
    else $('knowledge-search').focus();
  });
  $('clear-recents').addEventListener('click', () => {
    recent = [];
    renderRecents();
  });
  $('view-list').addEventListener('click', () => {
    listing.open = true;
    setDrawer(false);
    focusLibrary();
    save();
  });
  $('toggle-navigation').addEventListener('click', () => {
    if (document.body.classList.contains('list-open')) {
      listing.open = false;
      setDrawer(false);
      focusNavigation();
      save();
      return;
    }
    setDrawer(!$('navigation-panel').classList.contains('drawer-open'));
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
  $('main-panel').addEventListener(
    'scroll',
    () => {
      scrolls[navigation.selection.view] = $('main-panel').scrollTop;
      save();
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
    focusLibrary,
    resetReader: () => {
      readerKey = '';
    },
    resetScroll: (view) => {
      scrolls[view] = 0;
      panelScroll = 0;
      if (view === 'library') {
        reading = {};
        listing = {
          order: listing.order,
          query: '',
          page: 0,
          open: listing.open && !navigation.selection.id,
        };
      }
    },
    resumeView: (saved) => {
      if (saved.selection.view === 'review') {
        review.restore(saved.review);
        scrolls.review = saved.scrolls.review;
        return;
      }
      if (saved.selection.view === 'questions') {
        questions.restore(saved.questions);
        scrolls.questions = saved.scrolls.questions;
        return;
      }
      reading = saved.reading;
      savedFolders = saved.folders;
      listing = { ...saved.listing };
      search.apply(saved);
      navigationScroll = saved.navigationScroll;
      scrolls.library = saved.scrolls.library;
    },
    visit: (id) => {
      if (index.byId.has(id)) recent = [id, ...recent.filter((other) => other !== id)].slice(0, 20);
    },
  });
  /** @param {LibrarySnapshot} snapshot @param {LibraryRoute} [route] */
  function refreshSnapshot(snapshot, route) {
    if (idle.active) navigation.switchView('library');
    Object.assign(model, snapshot);
    Object.assign(index, LibraryModel.create(model));
    directory = undefined;
    readerKey = '';
    $('library-tree').replaceChildren();
    search.tree();
    metadata();
    navigate(route || navigation.selection);
  }
  if (model.authoring && typeof LibraryAuthoring !== 'undefined') {
    authoring = LibraryAuthoring.create(index, {
      selection: () => navigation.selection,
      refresh: (snapshot, note) =>
        refreshSnapshot(snapshot, note ? { view: 'library', id: note } : undefined),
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
