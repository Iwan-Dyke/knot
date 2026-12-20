/* Build the map and its keyboard-accessible record and evidence navigation. */
const LibraryMap = (() => {
  const { element, button, paged, routeLink } = LibraryDOM;
  const counted = (number, noun) => number + ' ' + noun + (number === 1 ? '' : 's');
  function create(index, navigate, filters, relationship, moved) {
    const panel = document.getElementById('network-map');
    let tree, source, scene, lastSelection, pickedCamera;
    function disclosures() {
      return [...panel.querySelectorAll('details[data-bundle][open]')].map((d) => d.dataset.bundle);
    }
    function hierarchy() {
      if (source !== index.nodes) {
        tree = LibraryMapModel.build(index.nodes, index.edges);
        source = index.nodes;
      }
      return tree;
    }
    const route = (map, id = null) => ({ view: 'graph', map, id });
    function locate(id) {
      return route(hierarchy().leaf.get(id) || 'all', id);
    }
    function render(selection, open = [], saved = null) {
      const previous = scene?.camera();
      // Choosing a visible mark selects in place. A search or a followed
      // link may be off screen and still gets its own destination.
      saved ??= pickedCamera;
      pickedCamera = null;
      scene?.stop();
      scene = null;
      const tree = hierarchy(),
        filtered = index.eligible(filters());
      const region = tree.regions.get(selection.map);
      const view = LibraryMapModel.project(tree, 'all', filtered.nodes, filtered.connections);
      panel.replaceChildren();
      if (!region) {
        panel.append(
          element('p', 'This area is unavailable.'),
          routeLink('Return to overview', route('all'), navigate),
        );
        return;
      }
      const { groups, bundles } = view;
      if (selection.map !== 'all') {
        const path = element('nav', undefined, 'map-path');
        path.setAttribute('aria-label', 'Map location');
        path.append(routeLink('Return to overview', route('all'), navigate));
        panel.append(path);
      }
      const status = element(
        'p',
        counted(filtered.nodes.length, 'record') +
          ' · ' +
          counted(filtered.connections.length, 'connection'),
        'map-summary',
      );
      status.setAttribute('role', 'status');
      panel.append(status);
      if (!filtered.nodes.length) {
        panel.append(element('p', 'No records match the current filters.'));
        return;
      }
      const groupByKey = new Map(groups.map((g) => [g.key, g]));
      const stage = element('div', undefined, 'map-stage');
      stage.setAttribute('role', 'group');
      stage.setAttribute(
        'aria-label',
        'Network map. Arrow keys pan, plus and minus zoom, and Home fits the graph.',
      );
      stage.tabIndex = 0;
      const tools = element('div', undefined, 'button-row map-tools');
      const detail = element('div');
      detail.hidden = true;
      function inspect(edges) {
        detail.hidden = false;
        detail.replaceChildren();
        paged(detail, edges, (edge) => relationship(edge, true), { size: 5 });
        detail.append(
          button('Close relationship', () => {
            detail.hidden = true;
            stage.focus();
          }),
        );
        detail.tabIndex = -1;
        detail.focus();
      }
      panel.append(tools, stage, detail);
      tools.setAttribute('aria-label', 'Map zoom');
      tools.setAttribute('role', 'group');
      const same = lastSelection?.id === selection.id && lastSelection?.map === selection.map;
      scene = LibraryMapScene.create(stage, tools, {
        tree,
        filtered,
        region,
        selected: selection.id,
        locate,
        moved,
        navigate(destination) {
          pickedCamera = scene.camera();
          navigate(destination);
        },
        inspect,
        start: saved ? null : previous,
        saved: saved ?? (same ? previous : null),
      });
      lastSelection = selection;
      if (selection.id && !filtered.nodes.some((n) => n.id === selection.id))
        panel.append(element('p', 'The selected record is outside the current filters.'));
      if (selection.id && tree.byId.has(selection.id))
        panel.append(
          button('Explore this record', () =>
            navigate({ view: 'graph', id: selection.id }, { focus: true }),
          ),
        );
      const neighbours = filtered.adjacent.get(selection.id) || [];
      if (neighbours.length) {
        const heading = LibraryDOM.details('Follow a connection');
        const targets = new Set();
        for (const edge of neighbours)
          targets.add(edge.from === selection.id ? edge.to : edge.from);
        paged(
          heading,
          [...targets],
          (id) => routeLink(tree.byId.get(id).title, locate(id), navigate),
          { size: 12 },
        );
        heading.className = 'map-neighbours';
        panel.append(heading);
      }
      const list = LibraryDOM.details('Browse all connections', open.length > 0);
      panel.append(list);
      if (!bundles.length) list.append(element('p', 'No connections match the current filters.'));
      const label = (key) => (key ? groupByKey.get(key).title : 'Other areas');
      for (const b of bundles) {
        const [a, c] = b.ends,
          count = b.edges.length;
        const title = a === c ? 'Within ' + label(a) : label(a) + ' ↔ ' + label(c);
        const details = LibraryDOM.details(title + ' · ' + counted(count, 'connection'));
        details.dataset.bundle = JSON.stringify(b.ends);
        details.open = open.includes(details.dataset.bundle);
        details.addEventListener('toggle', () => {
          if (details.open && details.childElementCount === 1)
            paged(details, b.edges, relationship, { size: 20 });
        });
        list.append(details);
      }
    }
    return { render, locate, disclosures, camera: () => scene?.savedCamera() };
  }
  return { create };
})();
