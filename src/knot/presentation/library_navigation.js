/* Route decisions are pure; this controller owns history and view lifecycle effects. */
const LibraryNavigation = (() => {
  const modelRoutes =
    typeof module !== 'undefined' && module.exports ? require('./library_model.js') : LibraryModel;
  /**
   * @param {LibraryRoute} current
   * @param {LibraryRoute} route
   * @param {LibraryRoute | null} [manual]
   */
  function transition(current, route, manual = null) {
    const review =
      route.view === 'review' && (route.review || (current.view === 'idle' && manual?.review));
    const question =
      route.view === 'questions' &&
      (route.question || (current.view === 'idle' && manual?.question));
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
          ...(question ? { question } : {}),
          ...(review ? { review } : {}),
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
        ...(route.view === 'library' && route.revision && route.pin ? { pin: route.pin } : {}),
        ...(question ? { question } : {}),
        ...(review ? { review } : {}),
        ...(route.view === 'graph' && route.map ? { map: route.map } : {}),
        ...modelRoutes.folderPath(route),
      },
    };
  }
  /**
   * @param {LibraryIndex} index
   * @param {LibraryGraphController} graph
   * @param {NavigationActions} actions
   */
  function create(
    index,
    graph,
    { idle, capture, apply, render, focusLibrary, resetReader, resetScroll, resumeView, visit },
  ) {
    const $ = LibraryDOM.byId;
    const model = index.model;
    /** @type {Map<number,LibrarySessionState>} */
    const sessions = new Map();
    const currentRoute = () => LibraryModel.route(location.hash, model.initial_record);
    /** @type {LibrarySessionState} */
    let idleReturn = null;
    /** @type {HTMLElement} */
    let idleFocus = null;
    let selection = currentRoute(),
      serial = 0,
      restoring = false;
    function save() {
      if (restoring || selection.view === 'idle') return;
      // Reopening the identical fragment can create an entry without a
      // hashchange event. Give it a session before leaving this view.
      if (history.state?.knotKey === undefined) {
        if (LibraryModel.hash(currentRoute()) !== LibraryModel.hash(selection)) return;
        history.replaceState({ knotKey: ++serial, fingerprint: model.manifest.fingerprint }, '');
      }
      sessions.set(history.state.knotKey, {
        ...structuredClone(capture()),
        previousKey: history.state.previousKey,
      });
    }
    /** @param {LibrarySessionState} saved */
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
    function focusQuestion(resume = false) {
      const selected =
        resume && $('question-results').querySelector('button[aria-expanded="true"]');
      (selected instanceof HTMLElement ? selected : $('question-title')).focus({
        preventScroll: true,
      });
    }
    // Only offer Back for a known in-page entry. Deep links have no assumed predecessor.
    const previousSession = () => sessions.get(history.state?.previousKey);
    $('back-selection').addEventListener('click', () => {
      if (previousSession()) history.back();
    });
    function paint() {
      const previous = previousSession()?.selection;
      $('back-selection').hidden =
        !previous ||
        (selection.view === 'graph' &&
          previous.view === 'library' &&
          previous.id === selection.id) ||
        !(
          selection.view === 'graph' ||
          selection.revision ||
          previous.view === 'graph' ||
          previous.view === 'questions' ||
          previous.view === 'review'
        );
      $('back-selection').textContent =
        previous?.view === 'review'
          ? '← Review'
          : previous?.view === 'questions'
            ? '← Questions'
            : previous?.view === 'graph' && selection.view === 'library'
              ? '← Graph'
              : '← Back';
      const trail = $('graph-trail');
      trail.replaceChildren();
      if (selection.view === 'graph') {
        let step = previousSession();
        for (
          let depth = 1;
          depth <= 8 && step?.selection.view === 'graph' && trail.childElementCount < 2;
          depth++
        ) {
          const { id, map } = step.selection;
          const title = map === 'all' ? 'Overview' : index.byId.get(id)?.title;
          if (title && (map || id !== selection.id)) {
            const back = LibraryDOM.button(title, () => history.go(-depth));
            back.title = title;
            trail.prepend(back);
          }
          step = sessions.get(step.previousKey);
        }
      }
      trail.hidden = !trail.childElementCount;
      if (selection.view === 'library' || selection.view === 'graph') visit(selection.id);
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
    /** @param {LibraryRoute} previous @param {boolean} focus */
    function prepareGraph(previous, focus) {
      if (selection.view === 'graph' && selection.id && !index.byId.has(selection.id)) {
        graph.setState({
          seed: null,
          full: false,
          branches: false,
          mapOpen: null,
          positions: {},
          camera: null,
        });
      } else if (selection.view === 'graph' && selection.map) {
        graph.setState({
          full: graph.full && selection.map === 'all',
          branches: false,
          mapOpen: null,
          inspected: null,
        });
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
          mapFocus: null,
          full: false,
          branches: false,
          mapOpen: null,
          positions: {},
          camera: null,
        });
      }
    }

    /** @param {LibraryRoute} route @param {NavigateOptions} [options] */
    function navigate(route, { focus = false, resume } = {}) {
      const plan = transition(selection, route, idleReturn?.selection);
      if (plan.kind === 'stay') return;
      const previous = selection;
      if (plan.kind === 'leave') leaveIdle();
      else save();
      if (plan.kind === 'enter') {
        idleReturn = structuredClone(capture(true));
        idleFocus = /** @type {HTMLElement} */ (document.activeElement);
      }
      const key = history.state?.knotKey;
      const readingKey = previous.view === 'library' ? key : history.state?.readingKey;
      const returnKey = plan.kind === 'enter' ? history.state?.knotKey : undefined;
      selection = plan.selection;
      history[/** @type {'pushState' | 'replaceState'} */ (plan.history + 'State')](
        {
          knotKey: ++serial,
          fingerprint: model.manifest.fingerprint,
          idleReturnKey: returnKey,
          previousKey: plan.kind === 'leave' ? history.state?.idleReturnKey : key,
          readingKey,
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

      prepareGraph(previous, focus);
      if (
        selection.view === 'questions' ||
        selection.view === 'review' ||
        previous.revision !== selection.revision ||
        previous.pin !== selection.pin ||
        previous.map !== selection.map ||
        previous.id !== selection.id ||
        previous.folder !== selection.folder ||
        previous.group !== selection.group
      )
        resetScroll(selection.view);
      if (resume) resumeView(resume);
      paint();
      save();
      if (selection.view === 'library') return focusLibrary();
      if (selection.view === 'questions') return focusQuestion(!!resume);
      if (selection.view === 'review') return $('review-title').focus({ preventScroll: true });
      const target = /** @type {HTMLElement} */ (
        selection.view === 'idle'
          ? $('idle-toggle')
          : (selection.view === 'graph' &&
              graph.onMap &&
              ($('network-map').querySelector('.map-landmark[aria-current="true"]') ||
                $('network-map').querySelector('.map-stage'))) ||
            $('selection-title')
      );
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
          branches: false,
          mapOpen: null,
          positions: {},
          expanded: [],
          collapsed: [],
          preferred: [],
          extra: 0,
          inspected: null,
          mapFocus: null,
          hops: 1,
        });
      }
      resetReader();
      paint();
      restoring = false;
      save();
      if (leavingIdle) restoreFocus();
      else if (saved && selection.view === 'questions') focusQuestion(true);
      else if (saved && selection.view === 'review')
        $('review-title').focus({ preventScroll: true });
      else if (saved && selection.view === 'library') focusLibrary();
      else if (previous.revision && selection.view === 'graph' && !$('active-relationship').hidden)
        $('active-relationship').focus({ preventScroll: true });
      else if (saved && selection.view === 'graph' && graph.onMap) {
        const map = $('network-map');
        const landmark = [...map.querySelectorAll('.map-landmark')].find(
          (link) => link.getAttribute('data-record') === previous.id,
        );
        /** @type {HTMLElement} */ (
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
      /** @param {string} view */
      switchView(view) {
        if (selection.view === view) return;
        const previous = previousSession();
        const inspected =
          view !== 'review'
            ? null
            : selection.view === 'questions'
              ? document
                  .querySelector('.question-row[aria-expanded="true"]')
                  ?.getAttribute('data-claim')
              : selection.view === 'graph'
                ? graph.getState().inspected
                : null;
        const pending = model.claims[inspected]?.status === 'Unreviewed';
        // Switching back on the same record resumes its investigation. A new
        // record or revision always starts with its own contextual question.
        if (
          (view === 'questions' || view === 'review') &&
          selection.view !== 'idle' &&
          previous?.selection.view === view &&
          (!pending || previous.review?.selected === inspected) &&
          ((view === 'review' && selection.pin) ||
            (previous.selection.id === selection.id &&
              previous.selection.revision === selection.revision))
        ) {
          navigate(previous.selection, { resume: previous });
          return;
        }
        if (view === 'library' && ['graph', 'questions', 'review'].includes(selection.view)) {
          const reading = sessions.get(history.state?.readingKey);
          if (reading && reading.selection.id === selection.id) {
            navigate(reading.selection, { resume: reading });
            return;
          }
        }
        const manual = selection.view === 'idle' ? idleReturn?.selection : selection;
        navigate({
          view,
          id: manual?.id,
          revision: ['library', 'questions', 'review'].includes(view) ? manual?.revision : null,
          ...(pending ? { review: { queue: 'claims', target: inspected } } : {}),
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
