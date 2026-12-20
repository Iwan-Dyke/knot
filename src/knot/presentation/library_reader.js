/* Reading, provenance and context renderers consume the shared snapshot only. */
const LibraryReader = (() => {
  const { element, button, details, section, field, badge, local, date, link, paged } = LibraryDOM;
  function create(index, navigate, onCollection) {
    const model = index.model;
    const recordLink = (id, view = 'library') =>
      link(index.byId.get(id) || { id, title: 'Not included: ' + id }, view, navigate);
    function citation(pin, { expanded = false, inline = false } = {}) {
      const source = model.sources[pin.revision],
        card = inline ? element('div') : details(source?.title || pin.revision, expanded);
      card.className = inline ? 'inline-pin' : 'evidence-card';
      card.append(element('blockquote', pin.quote));
      if (source) {
        const provenance = details('Revision, hashes and paths');
        const metadata = inline ? provenance : card;
        field(metadata, 'Original author', source.author);
        field(provenance, 'Revision', pin.revision);
        field(provenance, 'Snapshot SHA-256', source.sha256);
        field(provenance, 'Text SHA-256', source.text_sha256);
        field(provenance, 'Source path', source.snapshot);
        field(provenance, 'Evidence text path', source.text_path);
        const locator = pin.locator || {
          characterOffset: pin.character_offset,
          startLine: pin.start_line,
        };
        if (locator.startLine != null && locator.characterOffset != null)
          field(
            metadata,
            'Line ' + locator.startLine + ' · Character offset',
            locator.characterOffset,
          );
        field(provenance, 'Locator', JSON.stringify(locator));
        card.append(
          button('Open pinned source', () =>
            navigate({ view: 'library', id: source.note || pin.revision, revision: pin.revision }),
          ),
        );
        if (inline) {
          const line = locator.startLine == null ? '' : ' · Line ' + locator.startLine;
          card.append(element('small', (source.title || pin.revision) + line));
        }
        card.append(provenance);
        if (source.snapshot !== source.text_path)
          card.append(
            element(
              'p',
              'Text is a transcription/extraction; the original binary is not embedded.',
              'metadata',
            ),
          );
      }
      return card;
    }
    function claimCard(claim) {
      const card = details(
        `${claim.subject.label} → ${local(claim.predicate)} → ${claim.object.label}`,
      );
      card.className = 'evidence-card';
      card.firstElementChild.append(
        element('br'),
        badge(claim.status),
        badge(claim.origin),
        badge(claim.lifecycle || 'Active'),
      );
      card.append(element('p', claim.rationale));
      card.append(recordLink(claim.subject.id));
      if (!claim.object.literal) {
        card.append(document.createTextNode(' → '), recordLink(claim.object.id));
      } else {
        field(card, 'Value', claim.object.value ?? claim.object.id);
        field(card, 'Datatype', claim.object.datatype);
        field(card, 'Language', claim.object.language);
      }
      field(card, 'Assertion', claim.id);
      if (claim.classification)
        field(
          card,
          'Kind/type classification',
          `${claim.kind}: ${claim.classification.status} · ${claim.classification.rationale}`,
        );
      for (const theme of claim.themes || [])
        field(
          card,
          'Theme membership',
          `${theme.label} · ${theme.status || 'Author declared'} (separate from claim review)`,
        );
      for (const account of claim.evidence_accounts || [])
        field(card, 'Evidence qualification', JSON.stringify(account));
      for (const pin of claim.evidence || []) card.append(citation(pin));
      const events = model.reviews.filter(
        (e) => e.target === claim.id || e.replacement_id === claim.id,
      );
      for (const event of events) {
        const trail = details('Review: ' + event.action);
        field(trail, 'Reviewer', event.reviewer);
        field(trail, 'When', event.time);
        field(trail, 'Reason', event.reason);
        const previous = model.historical_claims[event.target];
        if (previous) {
          field(
            trail,
            'Historical claim',
            `${previous.subject_label} → ${local(previous.predicate)} → ${previous.object_label}`,
          );
          field(trail, 'State', `${local(previous.status)} · ${local(previous.lifecycle)}`);
          field(trail, 'Rationale', previous.rationale);
          previous.evidence.forEach((p) => trail.append(citation(p)));
        }
        if (event.replacement_id) field(trail, 'Replacement', event.replacement_id);
        card.append(trail);
      }
      return card;
    }
    function renderContext(parent, id, filters = {}, revision = null) {
      parent.replaceChildren();
      const record = index.byId.get(id);
      if (!record) {
        parent.append(element('p', 'Select a note or entity to inspect its context.', 'muted'));
        return;
      }
      if (revision && record.revision !== revision)
        parent.append(
          element(
            'p',
            'Connections below describe the current snapshot. The reader shows the explicitly selected historical revision.',
            'notice',
          ),
        );
      const identity = details('Record details');
      parent.append(identity);
      field(identity, 'Canonical ID', id);
      if (record.role === 'entity') {
        field(identity, 'Types', record.entityTypes.join(', '));
        for (const typing of record.typing || [])
          field(
            identity,
            'Typing qualification',
            `${typing.origin || 'Unknown'} · ${typing.status} ${typing.rationale || ''}`,
          );
        if (record.aliases?.length) field(identity, 'Aliases', record.aliases.join(' · '));
      }
      const groups = [
        [
          'Outgoing note links',
          (index.outgoing.get(id) || []).filter((e) => e.kind === 'link'),
          (e) => e.to,
        ],
        [
          'Backlinks',
          (index.incoming.get(id) || []).filter((e) => e.kind === 'link'),
          (e) => e.from,
        ],
        [
          'Related entities',
          (index.outgoing.get(id) || []).filter((e) => e.kind === 'association'),
          (e) => e.to,
        ],
        [
          'Associated notes',
          (index.incoming.get(id) || []).filter((e) => e.kind === 'association'),
          (e) => e.from,
        ],
      ];
      for (const [title, items, target] of groups)
        if (items.length) {
          const group = section(parent, title);
          paged(group, items, (e) => {
            const row = element('div', undefined, 'history-row');
            row.append(recordLink(target(e)), element('p', e.reason, 'metadata'));
            return row;
          });
        }
      const memberships = record.navigation?.themes || record.themes || [];
      if (memberships.length) {
        const group = section(parent, 'Other locations');
        for (const theme of memberships) {
          group.append(
            button(theme.label, () => onCollection('theme', theme.id, theme.label)),
            element('p', theme.status || 'Author declared navigation', 'metadata'),
          );
        }
      }
      if (record.sources?.length) {
        const group = section(parent, 'Sources of this curated note');
        record.sources.forEach((p) => group.append(citation(p)));
      }
      const all = index.claimIndex.get(id) || [],
        claims = all.filter(
          (c) =>
            (!filters.status || filters.status === 'all' || c.status === filters.status) &&
            (!filters.origin || filters.origin === 'all' || c.origin === filters.origin) &&
            (!filters.theme || c.themes.some((t) => t.id === filters.theme)) &&
            (!filters.kind || c.kind === filters.kind),
        );
      const group = section(parent, 'Source-backed relationships');
      if (all.length !== claims.length)
        group.append(
          element(
            'p',
            `${all.length - claims.length} relationships hidden by review/origin filters.`,
            'metadata',
          ),
        );
      paged(group, claims, claimCard);
      const inactive = Object.values(model.historical_claims).filter(
        (c) =>
          !model.claims[c.id] &&
          ((c.display_subject || c.subject) === id || (c.display_object || c.object) === id),
      );
      if (inactive.length) {
        const history = section(parent, 'Historical relationships');
        for (const c of inactive) {
          const card = details(`${c.subject_label} → ${local(c.predicate)} → ${c.object_label}`);
          card.append(badge(local(c.status)), badge(local(c.lifecycle)), element('p', c.rationale));
          c.evidence.forEach((p) => card.append(citation(p)));
          history.append(card);
        }
      }
    }
    function content(parent, source, format, settings) {
      const body = model.bodies[source.body];
      if (!body) {
        parent.append(
          element('p', 'This historical body is not included in this snapshot.', 'notice'),
        );
        return;
      }
      const toolbar = element('div', undefined, 'button-row'),
        article = element('div', undefined, 'reader-content');
      const draw = (raw = false) => {
        article.dataset.raw = String(raw);
        article.replaceChildren();
        if (raw || !body.html[format]) article.append(element('pre', body.text, 'source-text'));
        else {
          article.innerHTML = body.html[format];
          // Keep the original heading and anchor, but display a matching title just once.
          const heading = article.firstElementChild;
          if (
            heading?.matches('h1') &&
            heading.textContent.trim() === source.title &&
            !heading.querySelector('a, code, img')
          )
            heading.classList.add('repeated-title');
        }
      };
      toolbar.append(
        button('Formatted', () => draw()),
        button('Exact source', () => draw(true)),
      );
      const smaller = button('A−', () => {
        article.style.fontSize =
          Math.max(0.85, (parseFloat(article.style.fontSize) || 1.18) - 0.1) + 'rem';
      });
      const larger = button('A+', () => {
        article.style.fontSize =
          Math.min(2, (parseFloat(article.style.fontSize) || 1.18) + 0.1) + 'rem';
      });
      smaller.setAttribute('aria-label', 'Decrease reading text size');
      larger.setAttribute('aria-label', 'Increase reading text size');
      toolbar.append(smaller, larger);
      const options = details('Reading options');
      options.append(toolbar);
      parent.append(options, article);
      if (settings.size) article.style.fontSize = settings.size;
      draw(settings.raw);
      article.addEventListener('click', (event) => {
        const a = event.target.closest('a');
        if (!a) return;
        if (a.dataset.record) {
          event.preventDefault();
          navigate({ view: 'library', id: a.dataset.record });
        }
        if (a.dataset.anchor) {
          event.preventDefault();
          document.getElementById(a.dataset.anchor)?.scrollIntoView();
        }
      });
    }
    function render(parent, id, revision, settings = {}) {
      if (!revision && model.sources[id] && !index.byId.has(id)) revision = id;
      parent.replaceChildren();
      const record = index.byId.get(id),
        source = revision ? model.sources[revision] : null;
      if (revision) {
        const valid =
          record?.role === 'note'
            ? record.history.some((r) => r.revision === revision)
            : id === revision;
        if (!valid) {
          parent.append(
            element('p', 'This revision is not part of the selected record.', 'notice'),
          );
          return;
        }
        if (!source) {
          parent.append(
            element(
              'p',
              'Revision metadata is available, but this historical body is not included. It remains preserved in the dataset.',
              'notice',
            ),
            element('pre', `knot show ${id} --revision ${revision}`),
          );
          return;
        }
        const pin = details('Pinned source revision · hashes and ID');
        field(pin, 'Revision', revision);
        field(pin, 'Snapshot SHA-256', source.sha256);
        field(pin, 'Text SHA-256', source.text_sha256);
        field(parent, 'Author', source.author);
        parent.append(pin);
        if (record?.role === 'note' && record.revision !== revision)
          parent.append(button('Read current note', () => navigate({ view: 'library', id })));
        content(parent, source, source.format, settings);
        for (const pin of source.derivation?.sources || []) parent.append(citation(pin));
        return;
      }
      if (!record) {
        parent.append(
          element(
            'p',
            'Not included in this snapshot. No record was substituted by name.',
            'notice',
          ),
        );
        return;
      }
      if (record.role === 'note') {
        const byline = element('div', undefined, 'byline');
        byline.append(badge(record.kind || 'Unspecified kind'), badge(record.format));
        field(byline, record.method ? 'Curated author' : 'Author', record.author);
        field(byline, 'Modified', date(record.modified_at));
        parent.append(byline);
        if (record.qualification)
          parent.append(element('p', record.qualification, 'qualification'));
        content(parent, record, record.format, settings);
        if (record.sources.length) {
          const group = section(parent, 'Evidence and original authors');
          record.sources.forEach((p) => group.append(citation(p)));
        }
        const timeline = details(`Revision history (${record.history.length})`);
        field(timeline, 'Current revision as of export', record.revision);
        paged(timeline, [...record.history].reverse(), (r) => {
          const row = element('div', undefined, 'history-row');
          field(row, 'When', date(r.modified_at));
          field(row, 'Author', r.author);
          field(row, 'Saved by', r.agent);
          field(row, 'Reason', r.reason);
          field(row, 'Revision', r.revision);
          field(row, 'Body SHA-256', r.body_sha256);
          if (model.sources[r.revision])
            row.append(
              button(
                r.revision === record.revision ? 'Read current revision' : 'Read this revision',
                () => navigate({ view: 'library', id, revision: r.revision }),
              ),
            );
          else
            row.append(
              element(
                'p',
                'Body not included in this snapshot; preserved in the dataset.',
                'muted',
              ),
            );
          return row;
        });
        parent.append(timeline);
      } else {
        parent.append(element('p', 'Entity overview', 'eyebrow'));
        field(parent, 'Types', record.entityTypes.join(', '));
        field(parent, 'Aliases', record.aliases.join(' · ') || 'None recorded');
        const group = section(parent, 'Associated notes');
        paged(group, index.associated.get(id) || [], (note) => {
          const row = element('div', undefined, 'history-row');
          row.append(recordLink(note));
          return row;
        });
        const attributes = (index.claimIndex.get(id) || []).filter((c) => c.object.literal);
        if (attributes.length) {
          const values = section(parent, 'Attributes');
          attributes.forEach((c) => values.append(claimCard(c)));
        }
      }
    }
    return { render, renderContext, citation, claimCard };
  }
  return { create };
})();
