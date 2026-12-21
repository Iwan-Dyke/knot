/* Keep the graph filter control IDs and filter keys in one place. */
const LibraryGraphControls = (() => {
  const $ = LibraryDOM.byId;
  const fields = /** @type {const} */ ([
    ['claim-status', 'status'],
    ['claim-origin', 'origin'],
    ['claim-theme', 'theme'],
    ['claim-kind', 'kind'],
    ['graph-type', 'type'],
  ]);

  /** @param {GraphState} state */
  function sync(state) {
    $('claim-status').value = state.filters.status || 'all';
    $('claim-origin').value = state.filters.origin || 'all';
    $('claim-theme').value = state.filters.theme || '';
    $('claim-kind').value = state.filters.kind || '';
    $('graph-type').value = state.filters.type || '';
    $('cross-links').checked = state.cross;
    $('note-links').checked = state.filters.showNotes !== false;
    $('note-links').disabled = state.filters.status === 'Accepted';

    const activeFilters = fields
      .map(([id]) => $(id))
      .filter((field) => field.selectedIndex > 0)
      .map((field) => field.selectedOptions[0].textContent);
    if (!$('note-links').checked) activeFilters.push('Associated notes hidden');
    $('clear-filters').hidden = !activeFilters.length;
    document.querySelector('.graph-filters > summary').textContent = activeFilters.length
      ? 'Filters · ' + activeFilters.join(' · ')
      : 'Filters';
    $('node-spacing').value = String(state.spacing);
  }
  /**
   * @param {GraphState} state
   * @param {LibraryRoute} selection
   * @param {boolean} onMap
   */
  function mode(state, selection, onMap) {
    $('graph-panel').classList.toggle('map-mode', onMap);
    $('network-map').hidden = !onMap;
    $('cluster-options').hidden = !onMap;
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
  }
  /** @param {(patch:LibraryFilters|null)=>void} change */
  function bindFilters(change) {
    for (const [id, key] of fields) {
      $(id).addEventListener('change', () => change({ [key]: $(id).value }));
    }
    $('clear-filters').addEventListener('click', () => {
      change(null);
      const summary = document.querySelector('.graph-filters > summary');
      if (summary instanceof HTMLElement) summary.focus();
    });
    $('note-links').addEventListener('change', () =>
      change({ showNotes: $('note-links').checked }),
    );
  }

  return { sync, mode, bindFilters };
})();
