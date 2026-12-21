/* The index and the reader share the same paths as the folder tree. */
const LibraryFolders = (() => {
  const { byId: $, element, paged, routeLink } = LibraryDOM;
  const pageSize = 100;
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
    if (note && entry.detail) body.append(element('small', entry.detail, 'shared-themes'));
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
   * Give shared notes a single heading when they all lead to the same other theme.
   * @param {DirectoryEntry[]} entries
   * @param {string} title
   * @param {Navigate} navigate
   */
  function sections(entries, title, navigate) {
    const shared = entries.filter((entry) => entry.also?.length);
    if (!shared.length) return null;
    const other = shared[0].also[0];
    const common = shared.every(({ also }) => also.length === 1 && also[0].id === other.id);
    const unique = entries.length - shared.length;
    const starts = new Set(entries.filter((_, i) => i % pageSize === 0 || i === unique));
    /** @param {DirectoryEntry} entry @param {HTMLAnchorElement} link */
    return (entry, link) => {
      const overlap = !!entry.also.length;
      const label = !overlap
        ? 'Only in ' + title
        : common
          ? 'Also in '
          : 'Shared with other themes';
      if (overlap && !common) {
        const names = entry.also.map((theme) => theme.label).join(' · ');
        link
          .querySelector('.entry-content')
          .append(element('small', 'Also in ' + names, 'shared-themes'));
      }
      if (!starts.has(entry)) return link;
      const heading = element('h2', undefined, 'theme-section');
      const text = element('span', label);
      if (overlap && common)
        text.append(
          routeLink(other.label, { view: 'library', folder: 'theme:' + other.id }, navigate),
        );
      heading.append(
        text,
        element('span', String(overlap ? shared.length : unique), 'theme-number'),
      );
      const block = document.createDocumentFragment();
      block.append(heading, link);
      return block;
    };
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
    const notes = entries.filter((entry) => entry.note).length;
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
    order.hidden = notes < 2;
    order.value = state.order;
    const list = element('div', undefined, 'note-index');
    const draw = () => {
      const query = state.query.trim().toLocaleLowerCase();
      const matches = entries.filter((item) => item.title.toLocaleLowerCase().includes(query));
      const unit = !notes ? ' folders' : notes === entries.length ? ' notes' : ' entries';
      $('index-count').textContent = query
        ? matches.length + ' of ' + entries.length + unit
        : count(current.count);
      const section =
        state.order === 'title' &&
        !query &&
        entries[0]?.also &&
        sections(matches, current.title, navigate);
      order.querySelector('[value="title"]').textContent = section
        ? 'Title by section'
        : 'Title A–Z';
      list.classList.toggle('themed-list', !!section);
      if (notes && state.order !== 'title') {
        const date = state.order === 'modified' ? 'modified_at' : 'created_at';
        matches.sort((a, b) =>
          a.note && b.note
            ? (b.note[date] || '').localeCompare(a.note[date] || '')
            : Number(!!a.note) - Number(!!b.note),
        );
      } else if (query && selection.folder?.startsWith('theme:')) {
        matches.sort((a, b) => (a.note && b.note ? a.title.localeCompare(b.title) : 0));
      }
      list.replaceChildren();
      paged(
        list,
        matches,
        (entry) => {
          const link = row(index, entry, navigate, state.order);
          return section ? section(entry, link) : link;
        },
        {
          size: pageSize,
          initialPage: state.page,
          onPage: (page) => {
            state.page = page;
            $('main-panel').scrollTop = 0;
            list.querySelector('a')?.focus({ preventScroll: true });
            save();
          },
          empty: 'No matching entries.',
        },
      );
    };
    order.onchange = () => {
      state.order = order.value;
      state.page = 0;
      draw();
      save();
    };
    if (entries.length > pageSize) {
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
