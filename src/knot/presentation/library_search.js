/* Session-local search, paging and the lazy collection tree. */
const LibrarySearch = (() => {
  const { element, button, details, byId: $ } = LibraryDOM;
  /**
   * @param {LibraryIndex} index
   * @param {()=>LibraryRoute} selectionForView
   * @param {(record:LibraryRecord)=>void} choose
   * @param {()=>void} save
   */
  function create(index, selectionForView, choose, save) {
    const model = index.model;
    let page = 0,
      collectionTitle = 'All knowledge';
    /** @type {Collection} */
    let collection = { type: 'all' };
    /** @type {ReturnType<typeof setTimeout>} */
    let queryTimer;

    /** @returns {SearchState} */
    function capture() {
      return {
        query: $('knowledge-search').value,
        searchOptionsOpen: $('search-options').open,
        role: $('record-filter').value,
        kind: $('note-kind').value,
        collection,
        collectionTitle,
        page,
        branches: [...$('library-tree').querySelectorAll('details[open]')].map((d) =>
          d.getAttribute('data-branch'),
        ),
      };
    }
    /** @param {SearchState} saved */
    function apply(saved) {
      $('knowledge-search').value = saved.query;
      $('search-options').open = saved.searchOptionsOpen;
      $('record-filter').value = saved.role;
      $('note-kind').value = saved.kind;
      collection = saved.collection;
      collectionTitle = saved.collectionTitle;
      page = saved.page;
      for (const d of $('library-tree').querySelectorAll('details'))
        d.open = saved.branches.includes(d.dataset.branch);
    }
    /**
     * @param {LibraryRoute} selection
     * @param {ReturnType<LibraryIndex['search']>[number]} item
     */
    function resultRow(selection, item) {
      const { record, excerpt } = item,
        row = element('a', undefined, 'record-choice');
      row.href = LibraryModel.hash({ view: selection.view, id: record.id });
      row.setAttribute('aria-current', String(record.id === selection.id));
      row.dataset.record = record.id;
      row.append(
        element('span', record.title, 'record-title'),
        element(
          'small',
          record.role === 'note'
            ? `Note · ${record.kind || 'Unspecified'}`
            : record.entityTypes.join(' · '),
        ),
      );
      if (excerpt) row.append(element('small', excerpt));
      row.addEventListener('click', (event) => {
        if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
          event.preventDefault();
          choose(record);
        }
      });
      return row;
    }

    /** @param {number} total @param {number} size */
    function renderPages(total, size) {
      if (total > size) {
        const prev = button('Previous', () => {
            page--;
            renderResults();
            save();
          }),
          next = button('Next', () => {
            page++;
            renderResults();
            save();
          });
        prev.disabled = page === 0;
        next.disabled = (page + 1) * size >= total;
        $('result-pages').append(
          prev,
          element('span', `${page + 1} / ${Math.ceil(total / size)}`),
          next,
        );
      }
    }

    function renderResults() {
      const selection = selectionForView();
      const searching =
        $('knowledge-search').value.trim() ||
        $('note-kind').value ||
        $('record-filter').value !== 'all' ||
        collection.type !== 'all' ||
        collection.showAll;
      $('result-list').hidden = selection.view === 'library' && !selection.id && !searching;
      if ($('result-list').hidden) return;
      const results = index.search($('knowledge-search').value, {
        role: $('record-filter').value,
        kind: $('note-kind').value,
        collection,
      });
      const size = 100;
      page = Math.min(page, Math.max(0, Math.ceil(results.length / size) - 1));
      $('collection-title').textContent = collectionTitle;
      for (const choice of $('library-tree').querySelectorAll('button[data-collection]'))
        choice.setAttribute(
          'aria-current',
          String(choice.getAttribute('data-collection') === collection.type),
        );
      $('result-count').textContent =
        `${results.length} ${results.length === 1 ? 'record' : 'records'}`;
      $('search-results').replaceChildren();
      $('result-pages').replaceChildren();

      for (const item of results.slice(page * size, (page + 1) * size)) {
        $('search-results').append(resultRow(selection, item));
      }
      if (!results.length)
        $('search-results').append(
          element('p', 'No matching records. Try another collection or search.', 'muted'),
        );
      renderPages(results.length, size);
    }
    /**
     * @param {string} type
     * @param {string} id
     * @param {string} title
     * @param {{role?:string;entityType?:string}} [options]
     */
    function setCollection(type, id, title, options = {}) {
      collection = { type, id, entityType: options.entityType, showAll: type === 'all' };
      $('record-filter').value =
        options.role ||
        (['notes', 'unclassified', 'standalone', 'created', 'modified'].includes(type)
          ? 'note'
          : type === 'entities'
            ? 'entity'
            : 'all');
      collectionTitle = title;
      page = 0;
      renderResults();
      save();
    }
    /** @param {LibraryTheme} theme */
    function themeTypes(theme) {
      const subtopics = details('Entity types');
      subtopics.dataset.branch = 'theme-types:' + theme.id;
      subtopics.addEventListener('toggle', () => {
        if (subtopics.open && subtopics.childElementCount === 1) {
          const types = new Set(
            index.records
              .filter(
                (record) =>
                  index.memberships.get(record.id)?.has(theme.id) && record.role === 'entity',
              )
              .flatMap((record) => record.entityTypes),
          );
          for (const type of [...types].sort())
            subtopics.append(
              button(type, () =>
                setCollection('theme', theme.id, `${theme.label} · ${type}`, {
                  role: 'entity',
                  entityType: type,
                }),
              ),
            );
        }
        save();
      });
      return subtopics;
    }

    /** @param {LibraryTheme} theme */
    function themeBranch(theme) {
      const item = element('li'),
        branch = details(theme.label);
      branch.dataset.branch = 'theme:' + theme.id;
      branch.append(button('All records', () => setCollection('theme', theme.id, theme.label)));
      branch.append(
        button('Notes', () => {
          setCollection('theme', theme.id, theme.label + ' · Notes', { role: 'note' });
        }),
      );
      branch.append(
        button('Entities', () => {
          setCollection('theme', theme.id, theme.label + ' · Entities', { role: 'entity' });
        }),
      );
      branch.append(themeTypes(theme));
      item.append(branch);
      return item;
    }

    function tree() {
      const parent = $('library-tree');
      const more = details('More note collections');
      more.dataset.branch = 'note-collections';
      for (const [title, type] of [
        ['All knowledge', 'all'],
        ['All notes', 'notes'],
        ['All entities', 'entities'],
        ['Unclassified notes', 'unclassified'],
        ['Standalone notes', 'standalone'],
        ['Recently created', 'created'],
        ['Recently modified', 'modified'],
      ]) {
        const target = ['all', 'notes', 'entities'].includes(type) ? parent : more;
        const choice = button(title, () => setCollection(type, null, title));
        choice.dataset.collection = type;
        target.append(choice);
      }
      parent.append(more);
      const themes = details('Themes');
      themes.dataset.branch = 'themes';
      const themeList = element('ul');
      themes.append(themeList);
      themes.addEventListener('toggle', () => {
        if (themes.open && !themeList.childElementCount) {
          for (const theme of model.themes) themeList.append(themeBranch(theme));
        }
        save();
      });
      parent.append(themes);
      const types = details('Entity types');
      types.dataset.branch = 'types';
      const typeList = element('ul');
      types.append(typeList);
      types.addEventListener('toggle', () => {
        if (types.open && !typeList.childElementCount)
          for (const type of [...new Set(index.nodes.flatMap((n) => n.entityTypes))].sort()) {
            const row = element('li');
            row.append(button(type, () => setCollection('type', type, type)));
            typeList.append(row);
          }
        save();
      });
      parent.append(types);
    }
    $('knowledge-search').addEventListener('input', () => {
      clearTimeout(queryTimer);
      queryTimer = setTimeout(() => {
        page = 0;
        renderResults();
        save();
        performance.mark('knot-search-ready');
      }, 120);
    });
    for (const id of ['record-filter', 'note-kind'])
      $(id).addEventListener('change', () => {
        page = 0;
        renderResults();
        save();
      });

    return { capture, apply, renderResults, tree, setCollection };
  }
  return { create };
})();
