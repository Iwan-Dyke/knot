/* Virtual paths only. Every leaf references a note from the original snapshot. */
const LibraryDirectory = (() => {
  const root = { view: 'library' };

  /** @param {LibraryNote} note @param {LibraryRoute} [parent] @returns {DirectoryEntry} */
  function leaf(note, parent = root) {
    return { title: note.title, route: { ...parent, id: note.id }, note };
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
      key === 'subjects' ? 0 : key === 'kinds' ? 1 : key === 'unfiled' ? 3 : 2;
    const sorted = [...folders.values()].sort(
      (a, b) => order(a) - order(b) || a.title.localeCompare(b.title) || a.key.localeCompare(b.key),
    );
    for (const { key, title, count, groups } of sorted)
      roots.push({ route: { ...root, folder: key }, title, count, groups: groups.size });
    /** @type {WeakMap<LibraryNote[],DirectoryEntry[]>} */
    const leaves = new WeakMap();

    /** @type {Map<string,DirectoryEntry[]>} */
    const groups = new Map();
    /** @param {Folder} folder */
    function groupEntries(folder) {
      if (!groups.has(folder.key)) {
        const names =
          folder.key === 'subjects' &&
          labels.qualifiers(
            new Map([...folder.groups.keys()].map((id) => [id, index.byId.get(id)])),
          );
        const entries = [...folder.groups].map(([group, members]) => {
          const subject = folder.key === 'subjects' && index.byId.get(group);
          return {
            title: subject ? subject.title : group,
            detail: subject ? subject.entityTypes.join(' · ') : '',
            qualifier: names && names.get(group),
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
        const branch = group && children(top.route).find((entry) => entry.route.group === group);
        if (branch) {
          if (!selection.id || subject) return [top, branch];
          const entry = children(branch.route).find(({ note }) => note.id === selection.id);
          if (entry) return [top, branch, entry];
        } else if (!group && !selection.id) return [top];
      }
      if (record?.role === 'note') return [roots[0], children(root)[notes.indexOf(record)]];
      return !selection.id && !folder && roots.length ? [roots[0]] : [];
    }

    return { roots, children, path };
  }
  return { create, leaf };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryDirectory;
