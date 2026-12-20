/* Route decisions are pure; this controller owns history and view lifecycle effects. */
const LibraryNavigation = (() => {
  const modelRoutes =
    typeof module !== 'undefined' && module.exports ? require('./library_model.js') : LibraryModel;
  function transition(current, route, manual = null) {
    if (route.view === 'idle' && current.view === 'idle')
      return { kind: 'stay', selection: { ...current } };
    if (current.view === 'idle' && route.view && route.view !== 'idle')
      return {
        kind: 'leave',
        history: 'replace',
        selection: {
          view: route.view,
          id: route.id ?? manual?.id ?? null,
          revision: route.revision ?? (route.view === 'library' ? manual?.revision : null) ?? null,
          ...(route.view === 'graph' && (route.map || (!route.id && manual?.map))
            ? { map: route.map || manual.map }
            : {}),
          ...modelRoutes.folderPath(
            route.id || route.folder || route.view !== 'library' ? route : manual,
          ),
        },
      };
    return {
      kind: route.view === 'idle' ? 'enter' : 'navigate',
      history: 'push',
      selection: {
        view: route.view || current.view,
        id: route.id ?? null,
        revision: route.revision || null,
        ...(route.view === 'graph' && route.map ? { map: route.map } : {}),
        ...modelRoutes.folderPath(route),
      },
    };
  }
  function create(
    index,
    graph,
    { idle, capture, apply, render, resetReader, resetScroll, resumeReading, visit },
  ) {
    const $ = (id) => document.getElementById(id),
      model = index.model,
      sessions = new Map(),
      currentRoute = () => LibraryModel.route(location.hash, model.initial_record);
    let selection = currentRoute(),
      idleReturn = null,
      idleFocus = null,
      serial = 0,
      restoring = false;

    function save() {
      if (restoring || selection.view === 'idle') return;
      const key = history.state?.knotKey;
      if (key !== undefined) sessions.set(key, structuredClone(capture()));
    }
    function applyState(saved) {
      selection = { ...saved.selection };
      apply(structuredClone(saved));
    }
    function leaveIdle() {
      if (!idle().active) return false;
      idle().leave();
      if (idleReturn) applyState(idleReturn);
      idleReturn = null;
      return true;
    }
    function restoreFocus() {
      (idleFocus?.isConnected ? idleFocus : $('main-panel')).focus({ preventScroll: true });
    }
    // Only offer Back for a known in-page entry. Deep links have no assumed predecessor.
    const previousSession = () => sessions.get(history.state?.previousKey);
    $('back-selection').addEventListener('click', () => {
      if (previousSession()) history.back();
    });
    function paint() {
      const previous = previousSession()?.selection;
      $('back-selection').hidden =
        !!selection.map ||
        !previous ||
        (selection.view === 'graph' &&
          previous.view === 'library' &&
          previous.id === selection.id) ||
        !(selection.view === 'graph' || selection.revision || previous.view === 'graph');
      $('back-selection').textContent = previous?.map
        ? '← Map'
        : previous?.view === 'graph' && selection.view === 'library'
          ? '← Graph'
          : '← Back';
      if (selection.view !== 'idle') visit(selection.id);
      render();
      if (selection.view !== 'idle' || idle().active) return;
      let filters = idleReturn?.graph.filters || {};
      const encoded = new URLSearchParams(location.hash.slice(1)).get('filters');
      if (encoded) {
        try {
          const supplied = JSON.parse(encoded);
          filters = Object.fromEntries(
            ['status', 'origin', 'theme', 'kind', 'type', 'showNotes']
              .filter(
                (key) => typeof supplied?.[key] === (key === 'showNotes' ? 'boolean' : 'string'),
              )
              .map((key) => [key, supplied[key]]),
          );
        } catch {
          /* Invalid display settings cannot change the dataset or its scope. */
        }
      }
      idle().enter({ seed: idleReturn?.selection.id, filters });
    }
    function navigate(route, { focus = false, reading } = {}) {
      const plan = transition(selection, route, idleReturn?.selection);
      if (plan.kind === 'stay') return;
      const previous = selection;
      if (plan.kind === 'leave') leaveIdle();
      else save();
      if (plan.kind === 'enter') {
        idleReturn = structuredClone(capture(true));
        idleFocus = document.activeElement;
      }
      const key = history.state?.knotKey;
      const readingKey = previous.view === 'library' ? key : history.state?.readingKey;
      const returnKey = plan.kind === 'enter' ? history.state?.knotKey : undefined;
      selection = plan.selection;
      history[plan.history + 'State'](
        {
          knotKey: ++serial,
          fingerprint: model.manifest.fingerprint,
          idleReturnKey: returnKey,
          previousKey: plan.kind === 'leave' ? history.state?.idleReturnKey : key,
          readingKey,
          mapDepth:
            plan.selection.map && (!previous.map || history.state?.mapDepth)
              ? (history.state?.mapDepth || 0) + 1
              : 0,
        },
        '',
        LibraryModel.hash(selection),
      );
      if (plan.kind === 'leave') {
        resetReader();
        paint();
        save();
        restoreFocus();
        return;
      }
      if (selection.view === 'graph' && selection.id && !index.byId.has(selection.id)) {
        graph.setState({ seed: null, full: false, positions: {}, camera: null });
      } else if (
        focus ||
        (selection.view === 'graph' &&
          !selection.map &&
          selection.id &&
          ((!graph.seed && !graph.full) ||
            (previous.view === 'library' &&
              !graph.visible?.nodes.some((n) => n.id === selection.id))))
      ) {
        graph.setState({
          seed: selection.id,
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
      }
      if (
        previous.revision !== selection.revision ||
        previous.map !== selection.map ||
        previous.id !== selection.id ||
        previous.folder !== selection.folder ||
        previous.group !== selection.group
      )
        resetScroll(selection.view);
      if (reading) resumeReading(reading);
      paint();
      save();
      const target =
        selection.view === 'idle'
          ? $('idle-toggle')
          : (selection.map &&
              ($('network-map').querySelector('.map-landmark[aria-current="true"]') ||
                $('network-map').querySelector('.map-stage'))) ||
            $('selection-title');
      if (target.tagName !== 'A' && !target.matches('.map-stage'))
        target.tabIndex = selection.view === 'idle' ? 0 : -1;
      target.focus({ preventScroll: true });
    }
    function exitIdle() {
      if (!idle().active) return;
      if (history.state?.idleReturnKey !== undefined && sessions.has(history.state.idleReturnKey))
        history.back();
      else navigate(idleReturn?.selection || { view: 'graph' });
    }
    function restore() {
      const previous = selection;
      const leavingIdle = leaveIdle();
      restoring = true;
      const saved =
        history.state?.fingerprint === model.manifest.fingerprint
          ? sessions.get(history.state?.knotKey)
          : null;
      selection = currentRoute();
      if (selection.view === 'idle') {
        idleReturn = structuredClone(
          sessions.get(history.state?.idleReturnKey) || {
            ...capture(true),
            selection: { view: 'graph', id: null, revision: null },
          },
        );
        paint();
        restoring = false;
        return;
      }
      if (saved) applyState(saved);
      else {
        history.replaceState(
          { knotKey: ++serial, fingerprint: model.manifest.fingerprint },
          '',
          location.hash || LibraryModel.hash(selection),
        );
        graph.setState({
          seed: selection.id,
          full: false,
          positions: {},
          expanded: [],
          collapsed: [],
          preferred: [],
          extra: 0,
          inspected: null,
          hops: 1,
        });
      }
      resetReader();
      paint();
      restoring = false;
      save();
      if (leavingIdle) restoreFocus();
      else if (
        previous.revision &&
        selection.view === 'graph' &&
        !selection.map &&
        !$('active-relationship').hidden
      )
        $('active-relationship').focus({ preventScroll: true });
      else if (selection.map) {
        const map = $('network-map');
        const landmark = [...map.querySelectorAll('.map-landmark')].find(
          (link) => link.hash === LibraryModel.hash(previous),
        );
        (
          landmark ||
          map.querySelector('details[open] summary, .map-landmark[aria-current="true"]') ||
          map.querySelector('.map-stage') ||
          $('focused-graph')
        ).focus({ preventScroll: true });
      }
    }
    window.addEventListener('popstate', restore);
    window.addEventListener('hashchange', () => {
      if (JSON.stringify(currentRoute()) !== JSON.stringify(selection)) restore();
    });
    return {
      navigate,
      save,
      restore,
      exitIdle,
      leaveMap() {
        const depth = history.state?.mapDepth;
        if (depth) history.go(-depth);
        else navigate({ view: 'graph', id: selection.id || graph.seed }, { focus: true });
      },
      switchView(view) {
        if (selection.view === view) return;
        if (view === 'library' && selection.view === 'graph' && selection.id) {
          const reading = sessions.get(history.state?.readingKey);
          if (reading?.selection.id === selection.id) {
            navigate(reading.selection, { reading });
            return;
          }
        }
        const manual = selection.view === 'idle' ? idleReturn?.selection : selection;
        navigate({
          view,
          id: manual?.id,
          revision: view === 'library' ? manual?.revision : null,
          ...(view === 'library' ? modelRoutes.folderPath(manual) : {}),
          ...(view === 'graph' && manual?.map ? { map: manual.map } : {}),
        });
      },
      get selection() {
        return { ...selection };
      },
    };
  }
  return { create, transition };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryNavigation;
