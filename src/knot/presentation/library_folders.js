/* The path records how a reader reached a note that may appear in multiple folders. */
const LibraryFolders = (() => {
  const { element, paged, routeLink } = LibraryDOM;

  /**
   * @template T
   * @param {HTMLElement} panel
   * @param {T[]} items
   * @param {(item:T)=>string} label
   * @param {(item:T)=>Node} entry
   * @param {string} [empty]
   */
  function listing(panel, items, label, entry, empty) {
    if (items.length <= 100) {
      paged(panel, items, entry, { empty });
      return;
    }
    const prompt = element('label', 'Find in this folder', 'folder-search');
    const input = element('input');
    input.type = 'search';
    prompt.append(input);
    const results = element('div');
    panel.append(prompt, results);
    const filter = () => {
      const query = input.value.trim().toLocaleLowerCase();
      results.replaceChildren();
      paged(
        results,
        items.filter((item) => label(item).toLocaleLowerCase().includes(query)),
        entry,
        { empty: 'No matching entries.' },
      );
    };
    input.addEventListener('input', filter);
    filter();
  }

  /**
   * @param {HTMLElement} path
   * @param {Navigate} navigate
   * @param {LibraryRoute} selection
   * @param {Folder} folder
   * @param {boolean} inFolder
   * @param {boolean} hasNotes
   * @param {(key:string)=>string} groupTitle
   */
  function breadcrumbs(path, navigate, selection, folder, inFolder, hasNotes, groupTitle) {
    const root = { view: 'library' };
    path.replaceChildren();
    /** @param {string} label @param {LibraryRoute} route */
    const crumb = (label, route) => {
      if (path.childElementCount) {
        const separator = element('span', '›');
        separator.setAttribute('aria-hidden', 'true');
        path.append(separator);
      }
      path.append(routeLink(label, route, navigate));
    };
    if (selection.id || selection.folder) crumb('Library folders', root);
    if (inFolder && selection.group) crumb(folder.title, { ...root, folder: folder.key });
    if (inFolder && hasNotes && selection.id)
      crumb(groupTitle(selection.group), { ...root, folder: folder.key, group: selection.group });
  }

  /**
   * @param {LibraryIndex} index
   * @param {LibraryRoute} selection
   * @param {Navigate} navigate
   * @param {HTMLElement} path
   * @param {HTMLElement} panel
   */
  function render(index, selection, navigate, path, panel) {
    const root = { view: 'library' };
    const folder = selection.folder && index.noteFolders().get(selection.folder);
    const notes = selection.group && folder?.groups.get(selection.group);
    /** @param {string} key */
    const groupTitle = (key) => (folder.key === 'subjects' ? index.byId.get(key).title : key);
    const directory = !selection.id;
    const inFolder = folder && (directory || notes?.some((note) => note.id === selection.id));
    breadcrumbs(path, navigate, selection, folder, !!inFolder, !!notes, groupTitle);
    if (!directory) return undefined;
    panel.replaceChildren();
    /**
     * @param {string} label
     * @param {Partial<LibraryRoute>} route
     * @param {string} description
     * @param {boolean} isFolder
     */
    const row = (label, route, description, isFolder) => {
      const a = routeLink(label, { ...root, ...route }, navigate);
      a.className = 'directory-row ' + (isFolder ? 'folder-entry' : 'note-entry');
      a.append(element('small', description));
      return a;
    };
    /** @param {number} n */
    const count = (n) => n + (n === 1 ? ' note' : ' notes');
    if (!selection.folder) {
      const folders = [...index.noteFolders().values()].sort(
        (a, b) =>
          Number(b.key === 'subjects') - Number(a.key === 'subjects') ||
          Number(b.key === 'kinds') - Number(a.key === 'kinds') ||
          Number(a.key === 'unfiled') - Number(b.key === 'unfiled') ||
          a.title.localeCompare(b.title),
      );
      listing(
        panel,
        folders,
        (f) => f.title,
        (f) => row(f.title, { folder: f.key }, count(f.count), true),
        'No notes in this library yet.',
      );
      return 'Library folders';
    }
    if (!folder || (selection.group && !notes)) {
      panel.append(element('p', 'This folder is unavailable in this snapshot.'));
      return 'Folder unavailable';
    }
    if (!selection.group) {
      const groups = [...folder.groups.keys()].sort(
        (a, b) => groupTitle(a).localeCompare(groupTitle(b)) || a.localeCompare(b),
      );
      listing(panel, groups, groupTitle, (group) => {
        const type = folder.key === 'subjects' ? index.byId.get(group).entityTypes.join(' · ') : '';
        return row(
          groupTitle(group),
          { folder: folder.key, group },
          [type, count(folder.groups.get(group).length)].filter(Boolean).join(' · '),
          true,
        );
      });
      return folder.title;
    }
    listing(
      panel,
      notes,
      (note) => note.title,
      (note) =>
        row(
          note.title,
          { folder: folder.key, group: selection.group, id: note.id },
          note.author || '',
          false,
        ),
    );
    return groupTitle(selection.group);
  }
  return { render };
})();
