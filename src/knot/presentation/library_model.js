/* Canonical read model and bounded exploration; no DOM or storage dependencies. */
const LibraryModel = (() => {
  const commonJS = typeof module !== 'undefined' && module.exports;
  const searchText = commonJS ? require('./graph_filters.js').entitySearchText : entitySearchText;
  const exploration = commonJS ? require('./library_exploration.js') : LibraryExploration;
  const patterns = commonJS ? require('./library_question_pattern.js') : LibraryQuestionPattern;

  /**
   * @template T
   * @param {Map<string,T[]>} map
   * @param {string} key
   * @param {T} value
   */
  const add = (map, key, value) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  };

  /** @param {LibrarySnapshot} model @returns {LibraryRecord[]} */
  function sortedRecords(model) {
    return [
      ...Object.values(model.notes).map((n) => ({
        ...n,
        role: /** @type {const} */ ('note'),
        label: n.title,
        entityTypes: ['Note'],
      })),
      ...Object.values(model.entities).map((n) => ({
        ...n,
        role: /** @type {const} */ ('entity'),
        label: n.title,
        entityTypes: n.types,
      })),
    ].sort((a, b) => a.title.localeCompare(b.title) || a.id.localeCompare(b.id));
  }

  /** @param {LibrarySnapshot} model @param {LibraryRecord[]} records @param {RecordMap} byId */
  function graphRecords(model, records, byId) {
    const nodes = records.map((n) => ({
      ...n,
      kind: n.kind || 'Unspecified',
      themeIds: (n.navigation?.themes || n.themes || []).map((t) => t.id),
    }));
    const edges = model.relations
      .filter((e) => byId.has(e.from) && byId.has(e.to))
      .map((e) => ({
        ...e,
        navigation: e.kind !== 'claim',
        kind: e.kind === 'claim' ? e.knowledge_kind : byId.get(e.from)?.kind || 'Unspecified',
        themeIds: (e.themes || byId.get(e.from)?.navigation?.themes || []).map((t) => t.id),
      }));
    const attributes = Object.values(model.claims)
      .filter((c) => c.object.literal)
      .map((c) => ({
        id: c.id,
        from: c.subject.id,
        status: c.status,
        origin: c.origin,
        kind: c.kind,
        themeIds: c.themes.map((t) => t.id),
      }));

    return { nodes, edges, attributes };
  }

  /** @param {LibrarySnapshot} model */
  function indexRelations(model) {
    /** @type {Map<string,LibraryRelation[]>} */
    const incoming = new Map();
    /** @type {Map<string,LibraryRelation[]>} */
    const outgoing = new Map();
    /** @type {Map<string,string[]>} */
    const associated = new Map();
    /** @type {Map<string,LibraryClaim[]>} */
    const claimIndex = new Map();
    for (const e of model.relations) {
      add(outgoing, e.from, e);
      add(incoming, e.to, e);
      if (e.kind === 'association') add(associated, e.to, e.from);
    }
    for (const c of Object.values(model.claims)) {
      add(claimIndex, c.subject.id, c);
      if (!c.object.literal && c.object.id !== c.subject.id) add(claimIndex, c.object.id, c);
    }

    return { incoming, outgoing, associated, claimIndex };
  }

  /** @param {LibrarySnapshot} model @param {LibraryRecord[]} records */
  function themeMemberships(model, records) {
    const memberships = new Map(
      records.map((n) => [
        n.id,
        new Set((n.navigation?.themes || n.themes || []).map((t) => t.id)),
      ]),
    );
    for (const n of Object.values(model.notes))
      for (const eid of n.entities) {
        if (model.entities[eid])
          for (const t of n.navigation.themes) memberships.get(eid)?.add(t.id);
      }

    return memberships;
  }

  /** @param {LibrarySnapshot} model @param {LibraryRecord[]} records @param {RecordMap} byId */
  function buildFolders(model, records, byId) {
    /** @type {Map<string,Folder>} */
    const folders = new Map();
    const labels = new Map((model.themes || []).map((t) => [t.id, t.label]));

    /** @param {LibraryNote} note @param {string} key @param {string} title @param {string[]} groups */
    function fileNote(note, key, title, groups) {
      if (!folders.has(key)) folders.set(key, { key, title, count: 0, groups: new Map() });
      const folder = folders.get(key);
      folder.count++;
      for (const group of groups) add(folder.groups, group, note);
    }
    for (const note of records) {
      if (note.role !== 'note') continue;
      const themes = note.navigation?.themes || [];
      const subjects = note.entities.filter((id) => byId.get(id)?.role === 'entity');
      for (const theme of themes)
        fileNote(note, 'theme:' + theme.id, labels.get(theme.id) || theme.label || theme.id, [
          note.kind || 'Unspecified',
        ]);
      if (subjects.length) fileNote(note, 'subjects', 'Subjects', subjects);
      if (note.kind) fileNote(note, 'kinds', 'Note kinds', [note.kind]);
      if (!themes.length && !subjects.length && !note.kind)
        fileNote(note, 'unfiled', 'Unfiled', ['Unspecified']);
    }
    return folders;
  }

  /**
   * @param {LibraryRecord} record
   * @param {Collection} collection
   * @param {ReturnType<typeof indexRelations>} relations
   * @param {Map<string, Set<string>>} memberships
   */
  function inCollection(record, collection, relations, memberships) {
    if (collection.entityType && !record.entityTypes.includes(collection.entityType)) return false;
    const { id, role } = record;
    switch (collection.type) {
      case 'created':
      case 'modified':
      case 'notes':
        return role === 'note';
      case 'entities':
        return role === 'entity';
      case 'theme':
        return memberships.get(id)?.has(collection.id);
      case 'type':
        return record.entityTypes.includes(collection.id);
      case 'unclassified':
        return role === 'note' && !memberships.get(id)?.size;
      case 'standalone':
        return (
          role === 'note' &&
          !relations.incoming.has(id) &&
          !relations.outgoing.has(id) &&
          !relations.claimIndex.has(id)
        );
      case 'associated':
        return relations.associated.get(collection.id)?.includes(id);
      default:
        return true;
    }
  }

  /**
   * @param {LibrarySnapshot} model
   * @param {LibraryRecord[]} records
   * @param {ReturnType<typeof indexRelations>} relations
   * @param {Map<string, Set<string>>} memberships
   */
  function createSearch(model, records, relations, memberships) {
    const metadata = new Map(records.map((n) => [n.id, searchText(n)]));
    const bodyText = new Map(
      Object.entries(model.bodies).map(([id, b]) => [id, b.text.toLocaleLowerCase()]),
    );

    /** @param {string} query @param {SearchOptions} options */
    return function search(
      query = '',
      { role = 'all', kind = '', collection = { type: 'all' } } = {},
    ) {
      const matched = [],
        words = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
      for (const n of records) {
        if ((role !== 'all' && n.role !== role) || (kind && (n.kind || 'Unspecified') !== kind))
          continue;

        if (!inCollection(n, collection, relations, memberships)) continue;
        const meta = metadata.get(n.id),
          body = bodyText.get(n.body) || '';

        if (!words.every((word) => meta.includes(word) || body.includes(word))) continue;
        // Choose the first matching query word, even if a later word occurs earlier in the body.
        const word = words.find((word) => body.includes(word));
        const offset = word ? body.indexOf(word) : -1;
        matched.push({
          record: n,
          rank: words.every((word) => meta.includes(word)) ? 0 : 1,
          excerpt:
            offset < 0
              ? ''
              : model.bodies[n.body].text.slice(Math.max(0, offset - 35), offset + 130),
        });
      }
      const date =
        collection.type === 'created'
          ? 'created_at'
          : collection.type === 'modified'
            ? 'modified_at'
            : null;
      matched.sort(
        (a, b) =>
          a.rank - b.rank ||
          (date ? (b.record[date] || '').localeCompare(a.record[date] || '') : 0),
      );
      return matched;
    };
  }

  /** @param {LibrarySnapshot} model */
  function create(model) {
    const records = sortedRecords(model);
    const byId = new Map(records.map((n) => [n.id, n]));

    const { nodes, edges, attributes } = graphRecords(model, records, byId);
    const relations = indexRelations(model);
    const memberships = themeMemberships(model, records);
    const search = createSearch(model, records, relations, memberships);
    const { eligible, neighbourhood } = exploration.create(nodes, edges, attributes, byId);
    /** @type {Map<string,Folder>} */
    let folders;
    function noteFolders() {
      folders ??= buildFolders(model, records, byId);
      return folders;
    }
    return {
      model,
      records,
      byId,
      nodes,
      edges,
      search,
      eligible,
      neighbourhood,
      ...relations,
      memberships,
      noteFolders,
    };
  }

  /** @param {string} hash @param {string | null} initialRecord @returns {LibraryRoute} */
  function route(hash, initialRecord = null) {
    const params = new URLSearchParams(hash.replace(/^#/, ''));
    return {
      view: ['library', 'idle', 'questions', 'review'].includes(params.get('view'))
        ? params.get('view')
        : 'graph',
      id: hash ? params.get('id') : initialRecord,
      revision: params.get('revision'),
      ...(params.get('view') === 'library' && params.get('revision') && params.get('pin')
        ? { pin: params.get('pin') }
        : {}),
      ...(params.get('view') === 'questions' && params.get('ask')
        ? { question: questionParams(params) }
        : {}),
      ...(params.get('view') === 'review' && (params.has('queue') || params.has('target'))
        ? {
            review: {
              queue: params.get('queue') || 'claims',
              target: params.get('target') || undefined,
            },
          }
        : {}),
      ...(params.get('view') === 'graph' && params.get('map') ? { map: params.get('map') } : {}),
      ...folderPath({
        view: params.get('view'),
        folder: params.get('folder'),
        group: params.get('group'),
      }),
    };
  }

  /** @param {LibraryRoute} selection */
  function folderPath(selection) {
    if (selection?.view !== 'library' || !selection.folder) return {};
    return { folder: selection.folder, ...(selection.group ? { group: selection.group } : {}) };
  }

  /** @param {URLSearchParams} params @returns {QuestionSpec} */
  function questionParams(params) {
    const fields = ['subject', 'predicate', 'object', 'review', 'origin'];
    const steps = params.has('steps') && patterns.decode(params.get('steps'));
    if (params.has('steps') && (!steps || params.get('ask') !== 'claims'))
      return { ask: 'invalid' };
    return {
      ask: params.get('ask'),
      ...Object.fromEntries(
        fields.filter((key) => params.get(key)).map((key) => [key, params.get(key)]),
      ),
      ...(steps ? { steps } : {}),
    };
  }

  /** @param {LibraryRoute} selection */
  function hash(selection) {
    const params = new URLSearchParams({ view: selection.view });
    if (selection.id) params.set('id', selection.id);
    if (selection.view === 'graph' && selection.map) params.set('map', selection.map);
    if (selection.revision) params.set('revision', selection.revision);
    if (selection.view === 'library' && selection.revision && selection.pin)
      params.set('pin', selection.pin);
    if (selection.view === 'review' && selection.review) {
      params.set('queue', selection.review.queue);
      if (selection.review.target) params.set('target', selection.review.target);
    }
    if (selection.view === 'questions' && selection.question) {
      // Keep the same saved SELECT even if filters were chosen in a different order.
      const fields = /** @type {const} */ ([
        'ask',
        'subject',
        'predicate',
        'object',
        'review',
        'origin',
      ]);
      for (const key of fields) {
        const value = selection.question[key];
        if (value) params.set(key, value);
      }
      if (selection.question.steps) params.set('steps', JSON.stringify(selection.question.steps));
    }
    for (const [key, value] of Object.entries(folderPath(selection))) params.set(key, value);
    return '#' + params;
  }
  return { create, route, hash, folderPath };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryModel;
