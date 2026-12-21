/* The index and the reader share the same paths as the folder tree. */
const LibraryFolders = (() => {
  const { byId: $, element, paged, routeLink } = LibraryDOM;
  const shapes = {
    all: 'M4 4v16M9 4v16M14 5l4-1 4 15-4 1z',
    folder: 'M2 6a2 2 0 0 1 2-2h5l2.5 3H20a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2ZM2 10h20',
    subjects: 'M5 20v-1a7 7 0 0 1 14 0v1M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z',
    kinds: 'M3 3h9l9 9-9 9-9-9zM9 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z',
    note: 'M5 2.5h9l5 5v14H5ZM14 3v5h5M9 12h6M9 16h5',
    chevron: 'm9 6 6 6-6 6',
  };
  /** @param {keyof typeof shapes} name */
  function icon(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    const path = document.createElementNS(ns, 'path');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'library-icon ' + name);
    path.setAttribute('d', shapes[name]);
    svg.append(path);
    return svg;
  }

  /** @param {DirectoryEntry} entry */
  function symbol({ route, note }) {
    if (note) return icon('note');
    if (!route.folder) return icon('all');
    if (!route.group && (route.folder === 'subjects' || route.folder === 'kinds'))
      return icon(route.folder);
    return icon('folder');
  }

  /** @param {number} n */
  const count = (n) => n + (n === 1 ? ' note' : ' notes');

  /** @param {LibraryNote} note @param {string} text */
  function preview(note, text) {
    // Read only an opening paragraph. Treat markup and untrusted text literally.
    const heading = note.format === 'org' ? /^(?:\*+\s+|#\+\w+:)/ : /^#{1,6}\s+/;
    const lines = text
      .slice(0, 600)
      .split(/\r?\n/)
      .map((line) => line.trim());
    const start = lines.findIndex((line) => line && line !== note.title && !heading.test(line));
    if (start < 0) return '';
    const paragraph = lines.slice(start).join('\n').split('\n\n', 1)[0].replace(/\s+/g, ' ');
    return paragraph.length > 220 ? paragraph.slice(0, 220) + '…' : paragraph;
  }

  /**
   * @param {LibraryIndex} index
   * @param {DirectoryEntry} entry
   * @param {Navigate} navigate
   * @param {string} [order]
   */
  function row(index, entry, navigate, order = 'title') {
    const { route, title, note } = entry;
    const link = routeLink('', route, navigate);
    link.className = 'directory-row ' + (note ? 'note-entry' : 'folder-entry');
    const body = element('span', undefined, 'entry-content');
    const name = element('strong', title);
    if (entry.qualifier) name.append(element('small', entry.qualifier));
    body.append(name);
    const excerpt = note
      ? preview(note, index.model.bodies[note.body]?.text || '')
      : !entry.qualifier && entry.detail;
    if (excerpt) body.append(element('span', excerpt, 'entry-preview'));
    link.append(symbol(entry), body);
    const meta = element('span', undefined, 'entry-meta');
    if (note) {
      if (note.kind) meta.append(element('span', note.kind, 'note-kind'));
      if (note.author) meta.append(element('small', note.author));
      const date = order === 'modified' ? note.modified_at : order === 'created' && note.created_at;
      if (date) {
        const time = element('time', new Date(date).toLocaleDateString());
        time.dateTime = date;
        meta.append(time);
      }
    } else meta.append(element('small', count(entry.count)));
    link.append(meta, icon('chevron'));
    return link;
  }

  /**
   * @param {DirectoryEntry[]} path
   * @param {LibraryRoute} selection
   * @param {Navigate} navigate
   */
  function breadcrumbs(path, selection, navigate) {
    const nav = $('folder-path');
    nav.replaceChildren();
    if ($('library-trail').hidden) return;
    nav.append(routeLink('All notes', { view: 'library' }, navigate));
    for (const entry of path.slice(0, -1)) {
      if (!entry.route.folder || !selection.folder) continue;
      const separator = element('span', '›');
      separator.setAttribute('aria-hidden', 'true');
      nav.append(separator, routeLink(entry.title, entry.route, navigate));
    }
  }

  /**
   * @param {LibraryIndex} index
   * @param {NoteDirectory} directory
   * @param {LibraryRoute} selection
   * @param {Navigate} navigate
   * @param {IndexState} state
   * @param {()=>void} save
   */
  function listing(index, directory, selection, navigate, state, save) {
    const parent = $('reader-panel');
    parent.replaceChildren();
    const current = directory.path(selection).at(-1);
    const order = $('index-order');
    const entries = directory.children(selection);
    const notes = !selection.folder || !!selection.group;
    $('selection-title').textContent =
      current?.title || (selection.folder ? 'Folder unavailable' : 'All notes');
    $('index-tools').hidden = !current;
    $('index-count').textContent = count(current?.count || 0);
    if (!current) {
      parent.append(
        element(
          'p',
          selection.folder
            ? 'This folder is unavailable in this snapshot.'
            : 'No notes in this library yet.',
          'muted',
        ),
      );
      return;
    }
    order.hidden = !notes || entries.length < 2;
    order.value = state.order;
    const list = element('div', undefined, 'note-index');
    const draw = () => {
      const query = state.query.trim().toLocaleLowerCase();
      const matches = entries.filter((item) => item.title.toLocaleLowerCase().includes(query));
      $('index-count').textContent = query
        ? matches.length + ' of ' + entries.length + (notes ? ' notes' : ' folders')
        : count(current.count);
      if (notes && state.order !== 'title') {
        const date = state.order === 'modified' ? 'modified_at' : 'created_at';
        matches.sort((a, b) => (b.note[date] || '').localeCompare(a.note[date] || ''));
      }
      list.replaceChildren();
      paged(list, matches, (entry) => row(index, entry, navigate, state.order), {
        initialPage: state.page,
        onPage: (page) => {
          state.page = page;
          $('main-panel').scrollTop = 0;
          list.querySelector('a')?.focus({ preventScroll: true });
          save();
        },
        empty: 'No matching entries.',
      });
    };
    order.onchange = () => {
      state.order = order.value;
      state.page = 0;
      draw();
      save();
    };
    if (entries.length > 100) {
      const prompt = element('label', 'Find in this folder', 'folder-search');
      const input = element('input');
      input.type = 'search';
      input.value = state.query;
      input.addEventListener('input', () => {
        state.query = input.value;
        state.page = 0;
        draw();
        save();
      });
      prompt.append(input);
      parent.append(prompt);
    }
    parent.append(list);
    draw();
  }
  return { breadcrumbs, listing, count, row, symbol, icon };
})();
