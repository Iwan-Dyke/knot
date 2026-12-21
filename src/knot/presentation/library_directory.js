/* Virtual paths only. Every leaf references a note from the original snapshot. */
const LibraryDirectory = (() => {
  const root = { view: 'library' };

  /** @param {LibraryNote} note @param {LibraryRoute} [parent] @returns {DirectoryEntry} */
  function leaf(note, parent = root) {
    return { title: note.title, route: { ...parent, id: note.id }, note };
  }

  /**
   * Resolve one open theme. Only its own members can be filed, once each.
   * Paths use folder IDs so a rename or a new parent does not break a link.
   * @param {DirectoryEntry} top
   * @param {Folder} folder
   * @param {ThemeFolder[]} layout
   * @param {Map<string,LibraryTheme>} themes
   * @param {Map<string,string>} noteNames
   * @param {Map<string,string>} subjectNames
   */
  function themeBranch(top, folder, layout, themes, noteNames, subjectNames) {
    const members = new Map([...folder.groups.values()].flat().map((note) => [note.id, note]));
    /** @type {Map<string,DirectoryEntry[]>} */
    const branches = new Map(),
      locations = new Map(),
      paths = new Map();
    /**
     * @param {DirectoryEntry[]} path
     * @param {ThemeFolder[]} folders
     * @param {string[]} [ids]
     */
    function visit(path, folders, ids) {
      const parent = path.at(-1);
      /** @type {DirectoryEntry[]} */
      const entries = [];
      for (const item of folders) {
        const entry = {
          route: { ...top.route, group: item.id },
          title: item.title,
          qualifier: item.id.startsWith('subject:') && subjectNames.get(item.id.slice(8)),
          count: 0,
        };
        visit([...path, entry], item.folders, item.notes);
        if (entry.count) entries.push(entry);
      }
      /** @type {DirectoryEntry[]} */
      const notes = [];
      for (const id of ids || members.keys()) {
        const note = members.get(id);
        if (!note) continue;
        members.delete(id);
        const others = note.navigation.themes
          .filter(
            (theme) =>
              'theme:' + theme.id !== folder.key && 'theme:' + theme.id !== parent.route.group,
          )
          .map((theme) => themes.get(theme.id) || theme);
        // A section total is meaningful only when the whole theme is visible here.
        const flat = !ids && !entries.length;
        const entry = {
          ...leaf(note, parent.route),
          qualifier: noteNames.get(id),
          also: flat ? others : [],
          detail:
            !flat && others.length
              ? 'Also in ' + others.map((theme) => theme.label).join(' · ')
              : '',
        };
        notes.push(entry);
        locations.set(id, [...path, entry]);
      }
      notes.sort(
        (a, b) =>
          Number(!!a.also.length) - Number(!!b.also.length) ||
          a.title.localeCompare(b.title) ||
          a.note.id.localeCompare(b.note.id),
      );
      parent.count = entries.reduce((total, entry) => total + entry.count, notes.length);
      if (parent.count) {
        branches.set(parent.route.group, entries.concat(notes));
        paths.set(parent.route.group, path);
      }
    }
    visit([top], layout);
    return { branches, paths, locations };
  }

  /** @param {LibraryIndex} index */
  function create(index) {
    const folders = index.noteFolders();
    const notes = index.records.filter((record) => record.role === 'note');
    // Use the map's name disambiguation within each list, without starting a graph.
    const labels =
      typeof module !== 'undefined' && module.exports
        ? require('./library_map_labels.js')
        : LibraryMapLabels;
    const noteNames = labels.qualifiers(new Map(notes.map((note) => [note.id, note])));
    /** @type {DirectoryEntry[]} */
    const roots = notes.length ? [{ route: root, title: 'All notes', count: notes.length }] : [];
    /** @param {Folder} folder */
    const order = ({ key }) =>
      key === 'subjects' ? 0 : key === 'kinds' ? 1 : key === 'unfiled' ? 2 : 3;
    const sorted = [...folders.values()].sort(
      (a, b) => order(a) - order(b) || a.title.localeCompare(b.title) || a.key.localeCompare(b.key),
    );
    for (const { key, title, count, groups } of sorted)
      roots.push({
        route: { ...root, folder: key },
        title,
        count,
        groups: key.startsWith('theme:') ? count : groups.size,
      });
    /** @type {WeakMap<LibraryNote[],DirectoryEntry[]>} */
    const leaves = new WeakMap();

    const themes = new Map(index.model.themes.map((theme) => [theme.id, theme]));
    const layouts = new Map(Object.entries(index.model.theme_folders || {}));
    /** @type {Iterable<string>} */
    const subjects = folders.get('subjects')?.groups.keys() || [];
    const subjectNames = labels.qualifiers(
      new Map([...subjects].map((id) => [id, index.byId.get(id)])),
    );
    /** @type {Map<string, ReturnType<typeof themeBranch>>} */
    const opened = new Map();
    /** @param {Folder} folder */
    function theme(folder) {
      if (!opened.has(folder.key)) {
        const top = roots.find((entry) => entry.route.folder === folder.key);
        const layout = layouts.get(folder.key.slice(6)) || [];
        opened.set(folder.key, themeBranch(top, folder, layout, themes, noteNames, subjectNames));
      }
      return opened.get(folder.key);
    }

    /** @type {Map<string,DirectoryEntry[]>} */
    const groups = new Map();
    /** @param {Folder} folder */
    function groupEntries(folder) {
      if (!groups.has(folder.key)) {
        const entries = [...folder.groups].map(([group, members]) => {
          const subject = folder.key === 'subjects' && index.byId.get(group);
          return {
            listOnly: folder.key.startsWith('theme:'),
            title: subject ? subject.title : group,
            detail: subject ? subject.entityTypes.join(' · ') : '',
            qualifier: subject && subjectNames.get(group),
            route: { ...root, folder: folder.key, group },
            count: members.length,
          };
        });
        groups.set(
          folder.key,
          entries.sort(
            (a, b) => a.title.localeCompare(b.title) || a.route.group.localeCompare(b.route.group),
          ),
        );
      }
      return groups.get(folder.key);
    }

    /** @param {LibraryRoute} route @returns {DirectoryEntry[]} */
    function children(route) {
      /** @type {LibraryNote[]} */
      let members = notes;
      /** @type {LibraryRoute} */
      let parent = root;
      if (route.folder) {
        const folder = folders.get(route.folder);
        if (!folder) return [];
        // Existing theme/kind bookmarks still open their original subset.
        if (folder.key.startsWith('theme:') && !folder.groups.has(route.group))
          return theme(folder).branches.get(route.group) || [];
        if (!route.group) return groupEntries(folder);
        const group = folder.groups.get(route.group);
        if (!group) return [];
        members = group;
        parent = { ...root, folder: route.folder, group: route.group };
      }
      if (!leaves.has(members))
        leaves.set(
          members,
          members.map((note) => ({
            ...leaf(note, parent),
            qualifier: noteNames.get(note.id),
          })),
        );
      return leaves.get(members);
    }

    /**
     * An explicit folder must actually contain this record. A direct note link
     * belongs under All notes without guessing a preferred subject or theme.
     * @param {LibraryRoute} selection @returns {DirectoryEntry[]}
     */
    function path(selection) {
      const record = index.byId.get(selection.id);
      const subject = record?.role === 'entity';
      const folder = subject ? 'subjects' : selection.folder;
      const group = subject ? record.id : selection.group;
      const top = roots.find((entry) => entry.route.folder === folder);
      if (top && folder) {
        const source = folders.get(folder);
        if (folder.startsWith('theme:')) {
          const { paths, locations } = theme(source);
          if (selection.id && locations.has(selection.id)) return locations.get(selection.id);
          if (!selection.id && paths.has(group)) return paths.get(group);
        }
        const branch = group && groupEntries(source).find((entry) => entry.route.group === group);
        if (branch) {
          if (!selection.id || subject) return [top, branch];
          const entry = children(branch.route).find(({ note }) => note.id === selection.id);
          if (entry) return [top, branch, entry];
        } else if (!group && !selection.id) return [top];
      }
      if (record?.role === 'note') return [roots[0], children(root)[notes.indexOf(record)]];
      return !selection.id && !folder && roots.length ? [roots[0]] : [];
    }

    return { roots, children, path, hasThemeFolders: layouts.size > 0 };
  }
  return { create, leaf };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryDirectory;
