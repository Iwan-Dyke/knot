/* HTML graph names and verbs stay usable as links and buttons at every zoom. */
const LibraryMapLabels = (() => {
  /** @param {MapRecordName} record */
  function category(record) {
    return record.role === 'note'
      ? ['Note', record.kind].filter(Boolean).join(' · ')
      : record.entityTypes.join(' · ') || 'Entity';
  }

  /** @param {string} title */
  const key = (title) => title.trim().replace(/\s+/g, ' ').toLowerCase();

  /**
   * @param {Iterable<MapRecordName>} records
   * @param {(record: MapRecordName) => string} describe
   */
  function grouped(records, describe) {
    /** @type {Map<string, MapRecordName[]>} */
    const groups = new Map();
    for (const record of records) {
      const value = key(describe(record));
      if (!groups.has(value)) groups.set(value, []);
      groups.get(value).push(record);
    }
    return groups;
  }

  // If the alias is missing or shared, use a distinguishing piece of the
  // record ID. Longer suffixes are only needed when the short ones collide.
  /** @param {MapRecordName[]} peers @param {string} title @param {Map<string,string>} labels */
  function distinguish(peers, title, labels) {
    /** @param {MapRecordName} record */
    const alias = (record) =>
      record.aliases?.find((name) => key(name) && key(name) !== title) || '';
    for (const [name, group] of grouped(peers, alias)) {
      if (name && group.length === 1) {
        const record = group[0];
        labels.set(record.id, category(record) + ' · ' + alias(record));
        continue;
      }
      const longest = group.reduce((max, record) => Math.max(max, record.id.length), 0);
      let length = 6;
      while (
        length < longest &&
        new Set(group.map((record) => record.id.slice(-length))).size < group.length
      )
        length *= 2;
      for (const record of group) {
        const id = record.id;
        const reference = id.length > length ? '…' + id.slice(-length) : id;
        labels.set(id, category(record) + ' · ' + reference);
      }
    }
  }

  // Resolve names once across the snapshot so zoom and filters cannot
  // change the visible identity of a record.
  /** @param {ReadonlyMap<string, MapRecordName>} records */
  function qualifiers(records) {
    /** @type {Map<string, string>} */
    const labels = new Map();
    for (const [title, group] of grouped(records.values(), (record) => record.title)) {
      if (group.length === 1) continue;
      for (const peers of grouped(group, category).values()) {
        if (peers.length > 1) distinguish(peers, title, labels);
        else labels.set(peers[0].id, category(peers[0]));
      }
    }
    return labels;
  }

  /** @param {NamedMap} tree @param {string} id */
  function name(tree, id) {
    const title = tree.byId.get(id).title;
    const detail = tree.qualifiers.get(id);
    return detail ? title + ' (' + detail + ')' : title;
  }

  /** @param {HTMLAnchorElement} link @param {NamedMap} tree @param {string} id */
  function describe(link, tree, id) {
    const record = tree.byId.get(id);
    const description = tree.qualifiers.get(id) || category(record);
    const hint = tree.priorities.get(id);
    const priority = hint && LibraryMapPriorities.describe(hint);
    link.title = [record.title, description, priority].filter(Boolean).join(' · ');
    if (priority) link.setAttribute('aria-description', priority);
    else link.removeAttribute('aria-description');
  }

  /**
   * @param {HTMLElement} stage
   * @param {NamedMap} tree
   * @param {string} selected
   * @param {Navigate} navigate
   * @param {MapActions['inspect']} inspect
   */
  function create(stage, tree, selected, navigate, inspect) {
    const { element, button, routeLink } = LibraryDOM;
    /** @type {Map<string,HTMLAnchorElement>} */
    const labels = new Map();
    /** @type {Map<string,HTMLButtonElement>} */
    const verbs = new Map();
    /** @type {Map<string,LabelSize>} */
    const sizes = new Map();
    /** @param {string} id */
    function labelFor(id) {
      let link = labels.get(id);
      if (!link) {
        const record = tree.byId.get(id);
        const detail = tree.qualifiers.get(id);
        link = routeLink('', { view: 'graph', id }, navigate);
        link.className = 'map-landmark';
        const mark = element('span', undefined, 'map-mark');
        mark.setAttribute('aria-hidden', 'true');
        link.append(mark, element('span', record.title, 'map-name'));
        if (detail) link.append(element('small', detail));
        const description = detail || category(record);
        describe(link, tree, id);
        const kind = record.role === 'entity' && record.entityTypes.length ? 'entity, ' : '';
        link.setAttribute('aria-label', record.title + ', ' + kind + description);
        link.dataset.record = id;
        link.dataset.role = record.role;
        link.draggable = false;
        link.setAttribute('aria-current', String(id === selected));
        labels.set(id, link);
        stage.append(link);
      }
      return link;
    }
    /** @param {LibraryEdge} edge @param {boolean} parallel */
    function verbFor(edge, parallel) {
      let el = verbs.get(edge.id);
      if (!el) {
        const verb = LibraryMapEdges.verb(edge);
        el = button(verb, () => inspect(edge.id));
        el.className = 'map-verb';
        el.dataset.edge = edge.id;
        el.dataset.kind = edge.navigation ? 'navigation' : 'claim';
        const review = edge.navigation ? 'Saved navigation' : edge.status + ' · ' + edge.origin;
        if (parallel) el.append(element('small', edge.navigation ? 'Navigation' : edge.status));
        el.setAttribute(
          'aria-label',
          'Inspect ' +
            name(tree, edge.from) +
            ' → ' +
            verb +
            ' → ' +
            name(tree, edge.to) +
            ' · ' +
            review,
        );
        verbs.set(edge.id, el);
        stage.append(el);
      }
      return el;
    }
    // Append first, then read dimensions together to avoid forcing layout
    // for every new label on a wheel frame. Cache until the width changes.
    /** @param {string[]} ids */
    function measure(ids) {
      const fresh = ids.filter((id) => !sizes.has(id)).map(labelFor);
      for (const el of fresh)
        sizes.set(el.dataset.record, { w: el.offsetWidth, h: el.offsetHeight });
      return sizes;
    }
    /** @param {LibraryEdge} edge @param {boolean} parallel */
    function verbSize(edge, parallel) {
      const key = JSON.stringify([edge.label, !!edge.navigation, parallel && edge.status]);
      if (!sizes.has(key)) {
        const el = verbFor(edge, parallel);
        sizes.set(key, { w: el.offsetWidth, h: el.offsetHeight });
      }
      return sizes.get(key);
    }
    /**
     * @param {HTMLElement} el
     * @param {number} left
     * @param {number} top
     * @param {number} opacity
     */
    function position(el, left, top, opacity) {
      el.style.transform = 'translate(' + Math.round(left) + 'px,' + Math.round(top) + 'px)';
      el.style.setProperty('--map-opacity', String(opacity));
    }
    /** @param {MapLabel} p @param {boolean} hot */
    function positionLabel(p, hot) {
      const label = labelFor(p.id);
      // The mark shares the link's hit target, even over a denser layer of
      // unnamed points. Keep its centre exactly on the projected coordinate.
      const mark = /** @type {HTMLElement} */ (label.firstElementChild);
      mark.style.transform =
        'translate(' + (p.x - p.left) + 'px,' + (p.y - p.top) + 'px) translate(-50%, -50%)';
      label.classList.toggle('map-hot', hot);
      position(label, p.left, p.top, p.opacity);
    }
    /**
     * @param {Map<string,HTMLElement>} elements
     * @param {{has(id:string):boolean}} wanted
     */
    function retire(elements, wanted) {
      for (const [id, el] of elements) {
        if (wanted.has(id)) continue;
        if (el === document.activeElement) stage.focus({ preventScroll: true });
        el.remove();
        elements.delete(id);
      }
    }

    return { labels, verbs, sizes, positionLabel, verbFor, measure, verbSize, position, retire };
  }

  return { category, qualifiers, name, describe, create };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryMapLabels;
