/* Loaded only by the owner-local editor. Each save names one preference
   and the value the owner saw, even if a different record is now selected. */
const LibraryPriorityEditor = (() => {
  const { byId: $, element, button, details } = LibraryDOM;
  const choices = {
    default: 'Let the map choose. Cluster guides can promote this name when enabled.',
    normal: 'Use ordinary placement even if this record is a hub or bridge.',
    important: 'Give this name priority from the first zoom step.',
    landmark: 'Try to show this name in the overview, even with few connections.',
  };
  /** @param {string} value */
  const display = (value) => value[0].toUpperCase() + value.slice(1);
  /** @param {unknown} cause */
  function problem(cause) {
    const { status } = LibraryEditor.failure(cause);
    return status === 409
      ? 'This setting changed elsewhere. Refresh the Library before saving again.'
      : 'Could not confirm this setting. Retry or refresh the Library.';
  }

  /** @param {LibraryIndex} index @param {()=>void} changed */
  function create(index, changed) {
    const api = LibraryEditor.client(index.model.authoring);
    const toggle = $('cluster-guides');
    const hint = $('cluster-status');
    $('cluster-help').append(' Set individual priorities in Connections.');
    hint.textContent = 'Changes save to this dataset.';
    toggle.addEventListener('change', async () => {
      const settings = index.model.graph_priorities;
      const automatic = toggle.checked;
      const focused = document.activeElement === toggle;
      toggle.disabled = true;
      hint.textContent = 'Saving…';
      try {
        await api.priority({ automatic, expected: settings.automatic });
        index.model.graph_priorities.automatic = automatic;
        hint.textContent = 'Saved for this dataset.';
      } catch (cause) {
        hint.textContent = problem(cause);
        return;
      } finally {
        toggle.checked = index.model.graph_priorities.automatic;
        toggle.disabled = false;
        if (focused && document.activeElement === document.body)
          toggle.focus({ preventScroll: true });
      }
      changed();
    });

    const panel = details('Map priority');
    panel.className = 'map-priority';
    const title = element('label');
    const input = element('select');
    title.htmlFor = input.id = 'map-priority';
    for (const value of Object.keys(choices)) input.add(new Option(display(value), value));
    const help = element('p');
    help.id = 'priority-help';
    input.setAttribute('aria-describedby', help.id);
    const status = element('p');
    status.setAttribute('role', 'status');
    const save = button('Save priority', commit);
    const actions = element('div', undefined, 'button-row');
    actions.append(input, save);
    panel.append(title, actions, help, status);
    panel.hidden = true;
    $('connection-list').before(panel);

    /** @type {string} */
    let selected;
    let busy = false;
    /** @type {MapPriority} */
    let effective;
    /** @returns {PriorityChoice} */
    const current = () => index.model.graph_priorities.records[selected] || 'default';
    const choice = () => /** @type {PriorityChoice} */ (input.value);
    function sync() {
      help.textContent = choices[choice()];
      input.disabled = busy;
      save.disabled = busy || choice() === current();
      const automatic = current() === 'default' && effective;
      panel.firstElementChild.textContent =
        'Map priority · ' +
        (automatic ? display(effective.level) + ' (automatic)' : display(current()));
    }
    input.addEventListener('change', () => {
      status.textContent = '';
      sync();
    });

    async function commit() {
      const record = selected;
      const priority = choice();
      const focused = document.activeElement === save;
      busy = true;
      sync();
      status.textContent = 'Saving…';
      try {
        await api.priority({ record, priority, expected: current() });
        const { records } = index.model.graph_priorities;
        if (priority === 'default') delete records[record];
        else records[record] = priority;
        if (selected === record) {
          input.value = priority;
          status.textContent = 'Priority saved for this dataset.';
        }
      } catch (cause) {
        if (selected === record) status.textContent = problem(cause);
        return;
      } finally {
        busy = false;
        sync();
        if (selected === record && focused && document.activeElement === document.body)
          input.focus({ preventScroll: true });
      }
      changed();
    }
    /** @param {LibraryRecord | null} record @param {MapPriority} [priority] */
    function select(record, priority) {
      panel.hidden = !record;
      effective = priority;
      // Guide calculations complete asynchronously. Preserve a pending
      // choice and focus when they arrive for the same record.
      if (selected !== record?.id) {
        panel.open = false;
        selected = record?.id;
        if (!record) return;
        title.textContent =
          'Priority for ' + record.title + ' · ' + LibraryMapLabels.category(record);
        input.value = current();
        status.textContent = '';
      }
      if (!record) return;
      sync();
    }
    return { select };
  }
  return { create };
})();
