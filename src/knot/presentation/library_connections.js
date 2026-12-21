/* One relationship renderer for the inspector, connection list and map bundles. */
const LibraryConnections = (() => {
  const { element, button, link, paged, byId: $ } = LibraryDOM;

  /** @param {LibraryEdge} e */
  function description(e) {
    return e.navigation ? 'Saved navigation' : 'Claim · ' + e.status + ' · ' + e.origin;
  }

  /** @param {LibraryIndex} index @param {ConnectionActions} actions */
  function create(index, { navigate, citation, inspect, focus, branch }) {
    /** @param {LibraryEdge} e */
    function relationship(e, expanded = false, onMap = false) {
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
      if (claim?.relationship_label) LibraryDOM.field(row, 'RDF predicate', claim.predicate);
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

    /** @param {LibraryEdge | null} edge @param {boolean} onMap */
    function showDetail(edge, onMap) {
      const detail = $('active-relationship');
      detail.hidden = !edge;
      detail.replaceChildren();
      if (edge) {
        const clear = button(onMap ? '×' : 'Clear selection', () => inspect(null));
        if (onMap) {
          clear.title = 'Close inspection (Escape)';
          clear.setAttribute('aria-label', 'Clear selection');
        }
        detail.append(relationship(edge, true, onMap), clear);
      }
    }

    /**
     * @param {LibraryEdge} e
     * @param {ConnectionList} list
     * @param {Set<string> | null} visibleIDs
     */
    function connectionRow(e, list, visibleIDs) {
      const { id, state, visible, onMap, follow } = list;
      const target = e.from === id ? e.to : e.from,
        record = index.byId.get(target),
        row = element('div', undefined, 'connection');
      row.dataset.edge = e.id;
      const direction = e.from === id ? 'Outgoing → ' : 'Incoming ← ';
      row.append(
        element('small', direction + LibraryMapEdges.verb(e)),
        link(record, 'graph', follow),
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

      const action = visibleIDs.has(target) ? (expanded ? 'collapse' : 'expand') : 'include';
      const label = { include: 'Include', expand: 'Expand', collapse: 'Collapse' }[action];
      const change = button(label, () => branch(id, target, action));
      change.dataset.action = 'branch';
      row.append(change);
      return row;
    }

    /** @param {ConnectionList} list */
    function render(list) {
      const { id, state, visible, onMap, emptyMessage } = list;
      const parent = $('connection-list');
      const previous = /** @type {HTMLElement | null} */ (
        document.activeElement.closest('#connection-list [data-action]')
      );
      const previousId =
        previous?.closest('.connection')?.getAttribute('data-edge') || state.inspected;
      parent.replaceChildren();

      const edges = index.eligible(state.filters).adjacent.get(id) || [];
      $('connections-panel').firstElementChild.textContent = 'Connections (' + edges.length + ')';
      const visibleIDs = onMap ? null : new Set(visible?.nodes.map((n) => n.id));

      paged(parent, edges, (edge) => connectionRow(edge, list, visibleIDs), {
        size: 100,
        initialPage: Math.floor(edges.findIndex((e) => e.id === previousId) / 100),
        empty:
          !id && visible?.edges.length
            ? visible.edges.length +
              ' connections in the network. Select a record to list its connections.'
            : emptyMessage(id),
      });
      if (previous) {
        const row = [...parent.querySelectorAll('.connection')].find(
          (el) => el.getAttribute('data-edge') === previousId,
        );
        const action = row?.querySelector('[data-action="' + previous.dataset.action + '"]');
        if (action instanceof HTMLElement) action.focus({ preventScroll: true });
      }
    }

    return { relationship, showDetail, render };
  }
  return { create, description };
})();
