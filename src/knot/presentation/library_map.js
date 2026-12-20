/* The map and its text equivalents share one selection and one inspector. */
const LibraryMap = (() => {
  const { element, paged, routeLink, details } = LibraryDOM;
  const counted = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');
  function create(index, { navigate, relationship, inspect, moved, onFrame, fit }) {
    const $ = (id) => document.getElementById(id);
    const panel = $('network-map');
    const base = LibraryMapBase.create();
    let tree, source, scene, lastSelection, picked, preview, pending, cancel, live, emptyPose;
    let motion = [false, 100, null];
    function snapshot() {
      if (!scene) return emptyPose || null;
      const bundles = [...panel.querySelectorAll('details[data-bundle][open]')].map(
        (d) => d.dataset.bundle,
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
      pending = null;
      emptyPose = null;
      scene?.stop();
      scene = null;
      live?.stop();
      live = null;
    }
    function follow(destination) {
      if (lastSelection && destination.id === lastSelection.id && !lastSelection.map) {
        if (!$('active-relationship').hidden) inspect(null);
        return;
      }
      if (scene?.contains(destination.id)) picked = { ...snapshot(), via: lastSelection.id };
      navigate(destination);
    }
    function render(selection, filtered, inspected, saved, liveFilters) {
      const moving = !!liveFilters;
      if (source !== index.nodes) {
        cancel?.();
        stop();
        source = index.nodes;
        tree = picked = lastSelection = null;
        cancel = LibraryMapWorker.prepare(index, (layout) => {
          tree = layout;
          cancel = null;
          // A filter, a new selection, Library or Idle can supersede the
          // original request while layout runs. Mount only the latest view.
          if (!pending) return;
          const request = pending;
          const focus = document.activeElement === $('selection-title');
          render(...request);
          if (focus)
            (
              panel.querySelector('.map-landmark[aria-current="true"]') ||
              panel.querySelector('.map-stage')
            )?.focus({ preventScroll: true });
          moved();
        });
      }
      const content = $('map-contents');
      if (!tree) {
        pending = [selection, filtered, inspected, saved, liveFilters];
        content.setAttribute('aria-busy', 'true');
        content.replaceChildren(
          element('p', 'Laying out ' + counted(index.nodes.length, 'record') + '…', 'map-loading'),
        );
        $('map-browse').replaceChildren();
        $('map-zoom').replaceChildren();
        $('map-sheet').hidden = !inspected;
        return;
      }
      content.removeAttribute('aria-busy');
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
        return;
      }
      const stage = element('div', undefined, 'map-stage');
      stage.setAttribute('role', 'group');
      stage.setAttribute(
        'aria-label',
        'Knowledge graph. Arrow keys pan, plus and minus zoom, and Home fits the graph.',
      );
      stage.tabIndex = 0;
      const legend = element('div', undefined, 'map-legend');
      if (moving) legend.append(element('span', 'Live network · Drag a record to move it'));
      legend.append(
        element('span', 'Entity', 'map-entity-key'),
        element('span', 'Note', 'map-note-key'),
        element('span', 'Claim', 'map-claim-key'),
        element('span', 'Navigation', 'map-link-key'),
      );
      content.append(stage, legend);
      const edges = base.prepare(tree, filtered, selection.id, moving);
      if (base.sampled) legend.append(element('span', 'Background lines sampled'));
      // A selection or inspection can keep the running solver. A different
      // projection needs new springs. History restores its exact saved pose.
      if (!moving || restored || live?.points !== base.points) {
        live?.stop();
        const seed = restored || (previous?.live && { ...previous.live, settled: false });
        live = moving
          ? LibraryLive.create(tree, base.points, filtered.connections, seed, liveFilters)
          : null;
      }
      const neighbours = filtered.adjacent.get(selection.id) || [];
      const sheet = $('map-sheet');
      sheet.hidden = false;
      const body = $('map-preview');
      const via = saved?.via;
      const between = (id) => neighbours.filter((e) => e.from === id || e.to === id);
      const linked = via && via !== selection.id ? between(via) : [];
      function show(item) {
        if (!$('active-relationship').hidden) return;
        const record = tree.byId.get(item?.record || selection.id);
        const related =
          item?.record && item.record !== selection.id ? between(item.record) : linked;
        const edge =
          edges.get(item?.edge) ||
          (record?.role === 'entity' && related.length === 1 ? related[0] : null);
        body.replaceChildren();
        if (edge) {
          const claim = index.model.claims[edge.id],
            pin = claim?.evidence?.[0];
          const sentence =
            tree.byId.get(edge.from).title +
            ' → ' +
            LibraryMapEdges.verb(edge) +
            ' → ' +
            tree.byId.get(edge.to).title;
          body.append(
            element('strong', sentence),
            element(
              'small',
              edge.navigation ? 'Saved navigation' : 'Claim · ' + edge.status + ' · ' + edge.origin,
            ),
          );
          if (pin) body.append(element('blockquote', pin.quote));
          if (claim?.rationale || edge.reason)
            body.append(element('p', claim?.rationale || edge.reason));
        } else if (record) {
          const total = filtered.adjacent.get(record.id)?.length || 0;
          const type = record.role === 'note' ? 'Note' : record.entityTypes.join(' · ');
          body.append(
            element('strong', record.title),
            element('small', type + ' · ' + counted(total, 'connection')),
          );
          const note = index.model.bodies[record.body];
          let text = note?.text;
          if (note?.html?.[record.format]) {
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
                  ? 'More than one connection. Inspect each arrow for its own evidence.'
                  : 'Follow a name to read a preview. Inspect an arrow to see its source.'),
            ),
          );
        } else
          body.append(
            element(
              'p',
              'Zoom in for names and relationships. Drag to pan or select any mark to follow it.',
            ),
          );
      }
      preview = () => show(null);
      preview();
      scene = LibraryMapScene.create(stage, $('map-zoom'), {
        base,
        live,
        tree,
        filtered,
        region,
        selected: selection.id,
        navigate: follow,
        inspect,
        preview: show,
        moved,
        onFrame,
        fit,
        start: saved ? null : previous?.camera,
        saved,
        inspected,
      });
      live?.update(...motion);
      if (!selection.map && selection.id) return;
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
          const title =
            a === b ? 'Within ' + titles.get(a) : titles.get(a) + ' ↔ ' + titles.get(b);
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
    return {
      render,
      snapshot,
      follow,
      stop,
      syncMotion(...next) {
        motion = next;
        live?.update(...motion);
      },
      fit: () => scene?.fit(),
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
