/* DOM primitives keep evidence and record labels literal. */
const LibraryDOM = (() => {
  const { byId, element, button } = ViewerDOM;
  /** @param {string} title */
  const details = (title, open = false) => {
    const el = element('details');
    el.open = open;
    el.append(element('summary', title));
    return el;
  };
  /** @param {HTMLElement} parent @param {string} title */
  const section = (parent, title) => {
    const el = element('section', undefined, 'context-section');
    el.append(element('h3', title));
    parent.append(el);
    return el;
  };
  /**
   * @param {HTMLElement} parent
   * @param {string} name
   * @param {unknown} value
   */
  const field = (parent, name, value) => {
    parent.append(element('div', name + ': ' + (value ?? 'Not recorded'), 'metadata'));
  };
  /** @param {string} text */
  const badge = (text) => element('span', text, 'badge');
  /** @param {string} value */
  const local = (value) =>
    String(value || '')
      .split(':')
      .at(-1);
  /** @param {string} value */
  const date = (value) => (value ? new Date(value).toLocaleString() : 'Not recorded');
  /**
   * @param {{id:string; title:string}} record
   * @param {string} view
   * @param {Navigate} navigate
   * @param {string | null} [revision]
   */
  function link(record, view, navigate, revision = null) {
    return routeLink(record.title || record.id, { view, id: record.id, revision }, navigate);
  }
  /**
   * @param {string} title
   * @param {LibraryRoute} route
   * @param {Navigate} navigate
   */
  function routeLink(title, route, navigate) {
    const el = element('a', title);
    el.href = LibraryModel.hash(route);
    el.addEventListener('click', (event) => {
      if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
        event.preventDefault();
        navigate(route);
      }
    });
    return el;
  }
  /**
   * @template T
   * @param {HTMLElement} parent
   * @param {T[]} items
   * @param {(item:T)=>Node} render
   * @param {{size?:number; empty?:string; initialPage?:number; onPage?:(page:number)=>void}} [options]
   */
  function paged(
    parent,
    items,
    render,
    { size = 100, empty = 'None recorded.', initialPage = 0, onPage } = {},
  ) {
    const content = element('div'),
      controls = element('div', undefined, 'button-row');
    let page = Math.max(0, Math.min(initialPage, Math.ceil(items.length / size) - 1));
    parent.append(content, controls);
    /** @param {string} [direction] */
    const draw = (direction) => {
      content.replaceChildren();
      controls.replaceChildren();
      if (!items.length) content.append(element('p', empty, 'muted'));
      items.slice(page * size, (page + 1) * size).forEach((item) => content.append(render(item)));
      if (items.length > size) {
        const prev = button('Previous', () => {
            page--;
            draw('previous');
          }),
          next = button('Next', () => {
            page++;
            draw('next');
          });
        prev.disabled = page === 0;
        next.disabled = (page + 1) * size >= items.length;
        controls.append(
          prev,
          element(
            'span',
            `${page * size + 1}–${Math.min(items.length, (page + 1) * size)} of ${items.length}`,
          ),
          next,
        );
        if (direction && onPage) onPage(page);
        else if (direction)
          ((direction === 'next' && !next.disabled) || prev.disabled ? next : prev).focus();
      }
    };
    draw();
  }
  return {
    byId,
    element,
    button,
    details,
    section,
    field,
    badge,
    local,
    date,
    link,
    routeLink,
    paged,
  };
})();
