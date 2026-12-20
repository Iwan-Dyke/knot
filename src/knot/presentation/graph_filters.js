/* The exported snapshot stays immutable. Filters only change visibility. */

/** @param {FilterNode} node */
function entitySearchText(node) {
  return [node.label, node.id, ...(node.aliases || []), ...(node.entityTypes || [])]
    .join(' ')
    .toLocaleLowerCase();
}

/** @param {string} text @param {string} query */
function matchesSearch(text, query) {
  return query
    .trim()
    .toLocaleLowerCase()
    .split(/\s+/)
    .every((word) => text.includes(word));
}

/** @param {Facets} item */
function graphThemes(item) {
  return item.themeIds?.length ? item.themeIds : ['__unthemed__'];
}

/**
 * @param {FilterNode[]} nodes
 * @param {FilterEdge[]} edges
 * @param {FilterAttribute[]} attributes
 * @returns {GraphFilters}
 */
function initialFilters(nodes, edges, attributes = []) {
  const claims = [...edges.filter((e) => !e.organisation && !e.navigation), ...attributes];
  const context = [
    ...claims,
    ...edges.filter((e) => e.navigation),
    ...nodes.filter((n) => n.role === 'note'),
  ];
  const statuses = new Set(claims.map((e) => e.status));
  // Keep the initial mixed view distinct from an explicit accepted-only selection.
  if (nodes.some((n) => n.role === 'note') && statuses.has('Accepted')) statuses.add('Unreviewed');
  return {
    themes: new Set(context.flatMap(graphThemes)),
    types: new Set(
      nodes.filter((n) => n.role !== 'theme').flatMap((n) => n.entityTypes || ['Entity']),
    ),
    statuses,
    origins: new Set(claims.map((e) => e.origin)),
    hiddenEntities: new Set(),
    kind: '',
    focus: null,
    focusHops: 1,
    showThemes: true,
    showNotes: true,
  };
}

/**
 * Take a complete hop at a time. Theme hubs and literal attributes are
 * context and never shorten the distance between unrelated subjects.
 * @param {FilterEdge[]} connections
 * @param {GraphFilters} filters
 */
function graphFocus(connections, filters) {
  const reached = new Set([filters.focus]);
  /** @type {Set<string>} */
  const selected = new Set();
  /** @param {FilterEdge} edge */
  const available = (edge) =>
    !selected.has(edge.id) && (reached.has(edge.from) || reached.has(edge.to));
  for (let hop = 0; hop < (filters.focusHops ?? 1); hop++) {
    const next = connections.filter(available);
    if (!next.length) break;
    for (const edge of next) {
      selected.add(edge.id);
      reached.add(edge.from);
      reached.add(edge.to);
    }
  }
  return { reached, selected, canExpand: connections.some(available) };
}

/**
 * Only show memberships backed by a visible claim, attribute or note.
 * @template {FilterEdge} E
 * @param {FilterNode[]} nodes
 * @param {E[]} edges
 * @param {Set<string>} visible
 * @param {FilterAttribute[]} support
 * @param {Set<string>} themes
 */
function graphThemeLinks(nodes, edges, visible, support, themes) {
  const claimIds = new Set(support.map((e) => e.id));
  for (const node of nodes) {
    if (node.role === 'note' && visible.has(node.id)) claimIds.add(node.id);
  }
  const themeIds = new Map(nodes.filter((n) => n.role === 'theme').map((n) => [n.id, n.themeId]));
  return edges.filter(
    (e) =>
      e.organisation &&
      themes.has(themeIds.get(e.from)) &&
      visible.has(e.to) &&
      Object.keys(e.memberships || {}).some((id) => claimIds.has(id)),
  );
}

/**
 * @template {FilterNode} N
 * @template {FilterEdge} E
 * @template {FilterAttribute} A
 * @param {N[]} nodes
 * @param {E[]} edges
 * @param {GraphFilters} filters
 * @param {A[]} attributes
 */
function filterGraph(nodes, edges, filters, attributes = []) {
  const eligible = new Set(
    nodes
      .filter(
        (n) =>
          n.role !== 'theme' &&
          !filters.hiddenEntities.has(n.id) &&
          (n.entityTypes || ['Entity']).some((t) => filters.types.has(t)),
      )
      .map((n) => n.id),
  );
  /** @param {Facets} item */
  const matchesContext = (item) =>
    (!filters.kind || item.kind === filters.kind) &&
    graphThemes(item).some((t) => filters.themes.has(t));
  /** @param {FilterAttribute} e */
  const matchesClaim = (e) =>
    eligible.has(e.from) &&
    filters.statuses.has(e.status) &&
    filters.origins.has(e.origin) &&
    matchesContext(e);
  const acceptedOnly = filters.statuses.size === 1 && filters.statuses.has('Accepted');
  const showNotes = filters.showNotes && !acceptedOnly;
  let claims = edges.filter(
    (e) => !e.organisation && !e.navigation && eligible.has(e.to) && matchesClaim(e),
  );
  let shownAttributes = attributes.filter(matchesClaim);
  let navigation = showNotes
    ? edges.filter(
        (e) => e.navigation && eligible.has(e.from) && eligible.has(e.to) && matchesContext(e),
      )
    : [];

  const focus = filters.focus ? graphFocus([...claims, ...navigation], filters) : null;
  if (focus) {
    claims = claims.filter((e) => focus.selected.has(e.id));
    navigation = navigation.filter((e) => focus.selected.has(e.id));
    shownAttributes = shownAttributes.filter((e) => focus.reached.has(e.from));
  }

  const visible = new Set([
    ...claims.flatMap((e) => [e.from, e.to]),
    ...shownAttributes.map((e) => e.from),
  ]);
  for (const edge of navigation) {
    visible.add(edge.from);
    visible.add(edge.to);
  }
  if (showNotes) {
    for (const node of nodes) {
      if (
        node.role === 'note' &&
        eligible.has(node.id) &&
        matchesContext(node) &&
        (!focus || focus.reached.has(node.id))
      )
        visible.add(node.id);
    }
  }
  const themeLinks =
    filters.showThemes && !acceptedOnly
      ? graphThemeLinks(nodes, edges, visible, [...claims, ...shownAttributes], filters.themes)
      : [];
  for (const edge of themeLinks) visible.add(edge.from);
  return {
    nodes: nodes.filter((n) => visible.has(n.id)),
    claims,
    navigation,
    attributes: shownAttributes,
    themeLinks,
    canExpand: focus?.canExpand ?? false,
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { filterGraph, initialFilters, entitySearchText, matchesSearch };
}
