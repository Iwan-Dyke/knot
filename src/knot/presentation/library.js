/* Offline shell: shared selection, fragment routes and session-only navigation state. */
(() => {
  const $ = (id) => document.getElementById(id),
    { element, button, details, link } = LibraryDOM;
  const model = JSON.parse($('library-data').textContent),
    index = LibraryModel.create(model);
  $('knowledge-search').value = model.initial_search || '';
  let recent = [],
    page = 0,
    collection = { type: 'all' },
    collectionTitle = 'All knowledge',
    idle,
    authoring,
    navigation,
    queryTimer,
    readerKey = '',
    reading = {},
    panelScroll = 0,
    navigationScroll,
    scrolls = { library: 0, graph: 0 };
  const navigate = (...args) => navigation.navigate(...args);
  const save = () => navigation.save();
  const scrollPanel = () =>
    document.body.classList.contains('folder-view')
      ? document.querySelector('.workspace')
      : $('main-panel');
  const reader = LibraryReader.create(index, navigate, setCollection);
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
    const article = $('reader-panel').querySelector('.reader-content');
    return {
      size: article?.style.fontSize,
      raw: article?.dataset.raw === 'true',
      open: [...$('reader-panel').querySelectorAll('details')].map((d) => d.open),
    };
  }
  function state(includeRecents = false) {
    const selection = navigation.selection;
    return {
      selection: { ...selection },
      ...(includeRecents ? { recent: [...recent] } : {}),
      graph: graph.getState(),
      query: $('knowledge-search').value,
      searchOptionsOpen: $('search-options').open,
      role: $('record-filter').value,
      kind: $('note-kind').value,
      collection,
      collectionTitle,
      page,
      branches: [...$('library-tree').querySelectorAll('details[open]')].map(
        (d) => d.dataset.branch,
      ),
      reading: selection.view === 'library' ? readingState() : reading,
      panelScroll: $('context-panel').scrollTop,
      navigationScroll: $('navigation-panel').scrollTop,
      scrolls: { ...scrolls, [selection.view]: scrollPanel().scrollTop },
    };
  }
  function applyState(saved) {
    graph.setState(saved.graph);
    $('knowledge-search').value = saved.query;
    $('search-options').open = saved.searchOptionsOpen;
    $('record-filter').value = saved.role;
    $('note-kind').value = saved.kind;
    collection = saved.collection;
    collectionTitle = saved.collectionTitle;
    page = saved.page;
    scrolls = saved.scrolls;
    reading = saved.reading;
    panelScroll = saved.panelScroll;
    navigationScroll = saved.navigationScroll;
    for (const d of $('library-tree').querySelectorAll('details'))
      d.open = saved.branches.includes(d.dataset.branch);
    if (saved.recent) recent = [...saved.recent];
  }
  function choose(record) {
    const selection = navigation.selection;
    navigate(
      { view: selection.view, id: record.id },
      {
        focus: selection.view === 'graph' && !graph.full,
      },
    );
  }
  function renderResults() {
    const selection = navigation.selection;
    const searching =
      $('knowledge-search').value.trim() ||
      $('note-kind').value ||
      $('record-filter').value !== 'all' ||
      collection.type !== 'all' ||
      collection.showAll;
    $('result-list').hidden = selection.view === 'library' && !selection.id && !searching;
    if ($('result-list').hidden) return;
    const results = index.search($('knowledge-search').value, {
      role: $('record-filter').value,
      kind: $('note-kind').value,
      collection,
    });
    const size = 100;
    page = Math.min(page, Math.max(0, Math.ceil(results.length / size) - 1));
    $('collection-title').textContent = collectionTitle;
    for (const choice of $('library-tree').querySelectorAll('button[data-collection]'))
      choice.setAttribute('aria-current', String(choice.dataset.collection === collection.type));
    $('result-count').textContent =
      `${results.length} ${results.length === 1 ? 'record' : 'records'}`;
    $('search-results').replaceChildren();
    $('result-pages').replaceChildren();
    for (const item of results.slice(page * size, (page + 1) * size)) {
      const { record, excerpt } = item,
        row = element('a', undefined, 'record-choice');
      row.href = LibraryModel.hash({ view: selection.view, id: record.id });
      row.setAttribute('aria-current', String(record.id === selection.id));
      row.dataset.record = record.id;
      row.append(
        element('span', record.title, 'record-title'),
        element(
          'small',
          record.role === 'note'
            ? `Note · ${record.kind || 'Unspecified'}`
            : record.entityTypes.join(' · '),
        ),
      );
      if (excerpt) row.append(element('small', excerpt));
      row.addEventListener('click', (event) => {
        if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
          event.preventDefault();
          choose(record);
        }
      });
      $('search-results').append(row);
    }
    if (!results.length)
      $('search-results').append(
        element('p', 'No matching records. Try another collection or search.', 'muted'),
      );
    if (results.length > size) {
      const prev = button('Previous', () => {
          page--;
          renderResults();
          save();
        }),
        next = button('Next', () => {
          page++;
          renderResults();
          save();
        });
      prev.disabled = page === 0;
      next.disabled = (page + 1) * size >= results.length;
      $('result-pages').append(
        prev,
        element('span', `${page + 1} / ${Math.ceil(results.length / size)}`),
        next,
      );
    }
  }
  function setCollection(type, id, title, options = {}) {
    collection = { type, id, entityType: options.entityType, showAll: type === 'all' };
    $('record-filter').value =
      options.role ||
      (['notes', 'unclassified', 'standalone', 'created', 'modified'].includes(type)
        ? 'note'
        : type === 'entities'
          ? 'entity'
          : 'all');
    collectionTitle = title;
    page = 0;
    renderResults();
    save();
  }
  function tree() {
    const parent = $('library-tree');
    const more = details('More note collections');
    more.dataset.branch = 'note-collections';
    for (const [title, type] of [
      ['All knowledge', 'all'],
      ['All notes', 'notes'],
      ['All entities', 'entities'],
      ['Unclassified notes', 'unclassified'],
      ['Standalone notes', 'standalone'],
      ['Recently created', 'created'],
      ['Recently modified', 'modified'],
    ]) {
      const target = ['all', 'notes', 'entities'].includes(type) ? parent : more;
      const choice = button(title, () => setCollection(type, null, title));
      choice.dataset.collection = type;
      target.append(choice);
    }
    parent.append(more);
    const themes = details('Themes');
    themes.dataset.branch = 'themes';
    const themeList = element('ul');
    themes.append(themeList);
    themes.addEventListener('toggle', () => {
      if (themes.open && !themeList.childElementCount) {
        for (const theme of model.themes) {
          const item = element('li'),
            branch = details(theme.label);
          branch.dataset.branch = 'theme:' + theme.id;
          branch.append(button('All records', () => setCollection('theme', theme.id, theme.label)));
          branch.append(
            button('Notes', () => {
              setCollection('theme', theme.id, theme.label + ' · Notes', { role: 'note' });
            }),
          );
          branch.append(
            button('Entities', () => {
              setCollection('theme', theme.id, theme.label + ' · Entities', { role: 'entity' });
            }),
          );
          const subtopics = details('Entity types');
          subtopics.dataset.branch = 'theme-types:' + theme.id;
          subtopics.addEventListener('toggle', () => {
            if (subtopics.open && subtopics.childElementCount === 1) {
              const types = new Set(
                index.records
                  .filter(
                    (record) =>
                      index.memberships.get(record.id)?.has(theme.id) && record.role === 'entity',
                  )
                  .flatMap((record) => record.entityTypes),
              );
              for (const type of [...types].sort())
                subtopics.append(
                  button(type, () =>
                    setCollection('theme', theme.id, `${theme.label} · ${type}`, {
                      role: 'entity',
                      entityType: type,
                    }),
                  ),
                );
            }
            save();
          });
          branch.append(subtopics);
          item.append(branch);
          themeList.append(item);
        }
      }
      save();
    });
    parent.append(themes);
    const types = details('Entity types');
    types.dataset.branch = 'types';
    const typeList = element('ul');
    types.append(typeList);
    types.addEventListener('toggle', () => {
      if (types.open && !typeList.childElementCount)
        for (const type of [...new Set(index.nodes.flatMap((n) => n.entityTypes))].sort()) {
          const row = element('li');
          row.append(button(type, () => setCollection('type', type, type)));
          typeList.append(row);
        }
      save();
    });
    parent.append(types);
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
          ? selection.map
            ? 'Overview'
            : 'Graph'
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
    renderRecents();
    renderResults();
    reader.renderContext(
      $('context-content'),
      selection.id,
      library ? {} : graph.filters,
      selection.revision,
    );
    if (selection.view === 'library') {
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
    } else graph.draw();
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
    target.focus({ preventScroll: true });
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
  $('knowledge-search').addEventListener('input', () => {
    clearTimeout(queryTimer);
    queryTimer = setTimeout(() => {
      page = 0;
      renderResults();
      save();
      performance.mark('knot-search-ready');
    }, 120);
  });
  for (const id of ['record-filter', 'note-kind'])
    $(id).addEventListener('change', () => {
      page = 0;
      renderResults();
      save();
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
  const option = (select, value, title) => {
    const o = element('option', title || value);
    o.value = value;
    $(select).append(o);
  };
  function metadata() {
    for (const id of ['note-kind', 'claim-kind', 'claim-theme', 'graph-type']) {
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
    for (const id of ['note-kind', 'claim-kind', 'claim-theme', 'graph-type']) {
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
        tree();
        metadata();
        navigate(note ? { view: 'library', id: note } : navigation.selection);
      },
    });
  }
  tree();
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
