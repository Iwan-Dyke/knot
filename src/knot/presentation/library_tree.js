/* One tab stop. Browsing a branch never replaces a note in the reader. */
const LibraryTree = (() => {
  const { byId: $, element } = LibraryDOM;
  const { count, symbol, icon } = LibraryFolders;
  const size = 40;
  /** @param {DirectoryEntry} entry */
  const key = (entry) => LibraryModel.hash(entry.route);

  /**
   * @param {HTMLElement} tree
   * @param {(item:HTMLElement)=>void} focus
   * @param {(item:HTMLElement)=>void} toggle
   * @param {(item:HTMLElement)=>void} expandSiblings
   */
  function keyboard(tree, focus, toggle, expandSiblings) {
    let prefix = '',
      typed = 0;
    tree.addEventListener('keydown', (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.isComposing) return;
      const items = [...tree.querySelectorAll('[role=treeitem]')].filter(
        (row) => row instanceof HTMLElement,
      );
      const item = /** @type {HTMLElement} */ (event.target);
      const i = items.indexOf(item);
      if (i < 0) return;
      const open = item.getAttribute('aria-expanded');
      const parent = item.closest('[role=group]')?.previousElementSibling;
      switch (event.key) {
        case 'ArrowDown':
          focus(items[i + 1]);
          break;
        case 'ArrowUp':
          focus(items[i - 1]);
          break;
        case 'Home':
          focus(items[0]);
          break;
        case 'End':
          focus(items.at(-1));
          break;
        case '*':
          expandSiblings(item);
          break;
        case 'ArrowRight':
          if (open === 'false') toggle(item);
          else if (open === 'true') focus(items[i + 1]);
          break;
        case 'ArrowLeft':
          if (open === 'true') toggle(item);
          else if (parent instanceof HTMLElement) focus(parent);
          break;
        case 'Enter':
        case ' ':
          item.click();
          break;
        default: {
          if (event.key.length !== 1) return;
          const letter = event.key.toLocaleLowerCase();
          prefix = event.timeStamp - typed < 700 && prefix !== letter ? prefix + letter : letter;
          typed = event.timeStamp;
          const next = prefix.length === 1 ? i + 1 : i;
          focus(
            [...items.slice(next), ...items.slice(0, next)].find((row) =>
              row.dataset.title?.toLocaleLowerCase().startsWith(prefix),
            ),
          );
        }
      }
      event.preventDefault();
    });
  }

  /** @param {Navigate} navigate @param {()=>void} save */
  function create(navigate, save) {
    const tree = $('folder-tree');
    /** @type {NoteDirectory} */
    let directory;
    /** @type {LibraryRoute} */
    let selection;
    /** @type {DirectoryEntry[]} */
    let path = [];
    /** @type {Set<string>} */
    let expanded = new Set();
    /** @type {Map<string,number>} */
    let pages = new Map();
    /** @type {Map<string,HTMLElement>} */
    const rows = new Map();
    let cursor = '',
      scroll = 0,
      pending = false;
    /** @returns {FolderState} */
    function capture() {
      if (!directory) return undefined;
      return {
        expanded: [...expanded],
        pages: [...pages],
        focus: cursor,
        scroll: tree.clientHeight ? tree.scrollTop : scroll,
      };
    }

    /** @param {HTMLElement} item */
    function focus(item) {
      if (!item) return;
      rows.get(cursor)?.setAttribute('tabindex', '-1');
      cursor = item.dataset.path;
      item.tabIndex = 0;
      item.focus({ preventScroll: true });
      item.scrollIntoView({ block: 'nearest' });
    }
    /** @param {HTMLElement} item */
    function toggle(item) {
      const id = item.dataset.path;
      if (expanded.has(id)) expanded.delete(id);
      else expanded.add(id);
      cursor = id;
      draw();
      focus(rows.get(id));
      save();
    }
    keyboard(tree, focus, toggle, (item) => {
      const siblings = item.parentElement.parentElement;
      for (const sibling of siblings.querySelectorAll(':scope > li > [aria-expanded]')) {
        if (sibling instanceof HTMLElement) expanded.add(sibling.dataset.path);
      }
      cursor = item.dataset.path;
      draw();
      focus(rows.get(cursor));
      save();
    });

    /**
     * @param {DirectoryEntry} entry
     * @param {number} level
     * @param {number} position
     * @param {number} total
     */
    function row(entry, level, position, total) {
      const item = element('a');
      const id = key(entry);
      item.href = id;
      item.dataset.path = id;
      item.dataset.title = entry.title;
      item.tabIndex = -1;
      item.setAttribute('role', 'treeitem');
      item.setAttribute('aria-level', String(level));
      item.setAttribute('aria-posinset', String(position));
      item.setAttribute('aria-setsize', String(total));
      const label = element('span', entry.title, 'tree-title');
      if (entry.qualifier) label.append(element('small', entry.qualifier));
      if (entry.note) item.dataset.record = entry.note.id;
      else {
        item.setAttribute('aria-expanded', String(expanded.has(id)));
        item.append(icon('chevron'));
      }
      item.append(symbol(entry), label);
      if (!entry.note) {
        const total = element('span', String(entry.count), 'tree-count');
        total.setAttribute('aria-label', count(entry.count));
        item.append(total);
      }
      if (entry.detail) item.title = entry.title + ' · ' + entry.detail;
      if (path.includes(entry)) {
        if (entry === path.at(-1)) item.setAttribute('aria-current', 'page');
        else item.classList.add('on-path');
      }
      item.addEventListener('click', (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        const chevron = event.target instanceof Element && event.target.closest('.chevron');
        if (entry.note) navigate(entry.route);
        else if (
          !selection.id &&
          id !== LibraryModel.hash(selection) &&
          (!expanded.has(id) || (entry.route.folder?.startsWith('theme:') && !chevron))
        ) {
          navigate(entry.route);
          focus(rows.get(id));
        } else toggle(item);
      });
      rows.set(id, item);
      return item;
    }

    /**
     * Materialise a single page per open branch. Page controls stay in the
     * arrow-key sequence and focus the first new sibling when activated.
     * @param {HTMLElement} group
     * @param {DirectoryEntry[]} items
     * @param {string} parent
     * @param {number} level
     */
    function branch(group, items, parent, level) {
      const page = Math.min(
        pages.get(parent) || 0,
        Math.max(0, Math.ceil(items.length / size) - 1),
      );
      const start = page * size;
      /** @param {HTMLElement} child */
      const append = (child) => {
        const li = element('li');
        li.setAttribute('role', 'none');
        li.append(child);
        group.append(li);
        return li;
      };
      /** @param {number} target */
      const more = (target) => {
        const first = target * size;
        const id = parent + ':page:' + target;
        const button = LibraryDOM.button(
          (target > page ? 'Next ' : 'Previous ') +
            (first + 1) +
            '–' +
            Math.min(first + size, items.length) +
            ' of ' +
            items.length,
          () => {
            pages.set(parent, target);
            cursor = key(items[first]);
            draw();
            focus(rows.get(cursor));
            save();
          },
        );
        button.dataset.path = id;
        button.tabIndex = -1;
        button.setAttribute('role', 'treeitem');
        button.setAttribute('aria-level', String(level));
        rows.set(id, button);
        append(button);
      };
      if (page) more(page - 1);
      items.slice(start, start + size).forEach((entry, i) => {
        const item = row(entry, level, start + i + 1, items.length);
        const li = append(item);
        const previous = i && items[start + i - 1];
        if (
          level === 1 &&
          entry.route.folder?.startsWith('theme:') &&
          (!previous || !previous.route.folder?.startsWith('theme:'))
        ) {
          const label = element('span', 'Themes', 'theme-break');
          label.setAttribute('aria-hidden', 'true');
          li.prepend(label);
        }
        if (previous && previous.note && !previous.also?.length && entry.also?.length)
          li.classList.add('shared-start');
        if (!entry.note && expanded.has(key(entry))) {
          const children = element('ul');
          children.id = 'folder-children-' + rows.size;
          children.setAttribute('role', 'group');
          children.setAttribute('aria-label', entry.title);
          item.setAttribute('aria-owns', children.id);
          li.append(children);
          branch(children, directory.children(entry.route), key(entry), level + 1);
        }
      });
      if (start + size < items.length) more(page + 1);
    }

    function draw() {
      const top = tree.scrollTop;
      tree.replaceChildren();
      rows.clear();
      branch(tree, directory.roots, '', 1);
      tree.hidden = !rows.size;
      const missing = selection.folder && !selection.id && !path.length;
      $('folder-heading').textContent = missing
        ? 'Folder unavailable'
        : rows.size
          ? 'Folders'
          : 'No notes yet';
      $('collapse-folders').hidden = !expanded.size;
      const current = path.at(-1);
      $('locate-note').hidden = !current || (!selection.id && rows.has(key(current)));
      const selected = [...path].reverse().find((step) => rows.has(key(step)));
      if (!rows.has(cursor)) cursor = selected ? key(selected) : rows.keys().next().value;
      rows.get(cursor)?.setAttribute('tabindex', '0');
      tree.scrollTop = top;
    }

    // A hidden search pane or narrow reader cannot be scrolled until it opens.
    function show() {
      if (!tree.clientHeight) return;
      tree.scrollTop = scroll;
      if (pending) rows.get(cursor)?.scrollIntoView({ block: 'nearest' });
      pending = false;
    }
    /** @param {DirectoryEntry[]} [steps] */
    function reveal(steps = path) {
      let parent = '';
      let entries = directory.roots;
      for (const step of steps) {
        const position = entries.indexOf(step);
        pages.set(parent, Math.floor(position / size));
        parent = key(step);
        if (!step.note && (step !== steps.at(-1) || step.route.folder)) {
          expanded.add(parent);
          entries = directory.children(step.route);
        }
      }
      cursor = parent;
      pending = true;
    }
    /** @param {string} id */
    function showTheme(id) {
      const target = directory?.roots.find((entry) => entry.route.folder === 'theme:' + id);
      if (!target) return;
      if (!selection.id && path[0] !== target) return navigate(target.route);
      reveal(path[0] === target ? path : [target]);
      draw();
      show();
    }
    $('locate-note').addEventListener('click', () => {
      reveal();
      draw();
      show();
      focus(rows.get(cursor));
      save();
    });
    $('collapse-folders').addEventListener('click', () => {
      expanded.clear();
      draw();
      focus(rows.get(cursor));
      save();
    });
    tree.addEventListener(
      'scroll',
      () => {
        if (tree.clientHeight) scroll = tree.scrollTop;
      },
      { passive: true },
    );

    /** @param {NoteDirectory} source @param {LibraryRoute} route @param {FolderState} [saved] */
    function render(source, route, saved) {
      selection = route;
      // Leave room for the theme choices instead of opening a long subject list above them.
      if (!directory && !route.id && !route.folder && !saved && !source.hasThemeFolders) {
        const first = source.roots.slice(1).find((entry) => entry.groups <= 12) || source.roots[1];
        if (first) expanded.add(key(first));
      }
      directory = source;
      path = directory.path(route).filter((entry) => !entry.listOnly);
      if (saved) {
        expanded = new Set(saved.expanded);
        pages = new Map(saved.pages);
        cursor = saved.focus;
        scroll = saved.scroll;
        pending = false;
      } else reveal();
      draw();
      show();
    }
    return { capture, render, show, showTheme };
  }
  return { create };
})();
