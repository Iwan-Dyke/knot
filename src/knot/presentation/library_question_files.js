/* Portable answers. Keep each citation, even when multiple claims use one passage. */
const LibraryQuestionFiles = (() => {
  const questions =
    typeof module !== 'undefined' && module.exports
      ? require('./library_question_model.js')
      : LibraryQuestionModel;

  /** @param {string[][]} rows */
  function csv(rows) {
    // Quoting alone does not prevent a spreadsheet interpreting a cell as a formula.
    return (
      rows
        .map((row) =>
          row
            .map((value) => {
              const text = value ?? '';
              const prefix = /^[\s\u0000-\u001f]*[=+@\-＝＋－＠]|^[\t\r\n]/u.test(text) ? "'" : '';
              return '"' + prefix + text.replaceAll('"', '""') + '"';
            })
            .join(','),
        )
        .join('\r\n') + '\r\n'
    );
  }

  /** @param {string} text */
  function markdown(text) {
    return String(text)
      .replace(/([\\`*_[\]<>|#~!])/g, '\\$1')
      .replace(/\r?\n/g, '\n> ');
  }

  /** @param {QuestionClaim} claim */
  function verb(claim) {
    return claim.relationship_label || questions.verb(claim.predicate);
  }

  /** @param {QuestionResult} result @param {LibrarySnapshot} model */
  function records(result, model) {
    return result.rows.flatMap(({ claim, pins, path, step }) =>
      pins.map((pin) => {
        const { subject, object } = claim;
        const source = model.sources[pin.revision];
        return {
          ...(path ? { path: String(path), step: String(step) } : {}),
          subject: subject.label,
          relationship: verb(claim),
          object: object.label,
          review: claim.status,
          origin: claim.origin,
          source: source?.title || '',
          line: String(pin.locator?.startLine ?? pin.start_line ?? ''),
          quote: pin.quote,
          rationale: claim.rationale,
          author: source?.author || '',
          qualification: claim.evidence_accounts?.length
            ? JSON.stringify(claim.evidence_accounts)
            : '',
          claim: claim.id,
          subject_id: subject.id,
          predicate: claim.predicate,
          object_id: object.literal ? '' : object.id,
          value: object.literal ? (object.value ?? object.id) : '',
          datatype: object.datatype || '',
          language: object.language || '',
          citation: pin.id || '',
          revision: pin.revision,
          character_offset: String(pin.locator?.characterOffset ?? pin.character_offset ?? ''),
          sha256: source?.sha256 || '',
          text_sha256: source?.text_sha256 || '',
        };
      }),
    );
  }

  /** @param {string} format @param {string} title @param {QuestionResult} result @param {LibrarySnapshot} model */
  function answer(format, title, result, model) {
    const rows = records(result, model);
    if (format === 'json')
      return JSON.stringify(
        { question: title, snapshot: model.manifest.fingerprint, partial: result.partial, rows },
        null,
        2,
      );
    if (format === 'csv')
      return csv([Object.keys(rows[0]), ...rows.map((row) => Object.values(row))]);
    const lines = ['# ' + markdown(title), '', 'Snapshot ' + model.manifest.generated_at, ''];
    if (result.partial)
      lines.push(
        'Only the first ' + result.rows.length / result.width + ' matches are included.',
        '',
      );
    for (const row of rows) {
      const step = row.path ? `Match ${row.path} · Step ${row.step} · ` : '';
      lines.push(
        '## ' + step + [row.subject, row.relationship, row.object].map(markdown).join(' → '),
        '',
        [row.review, row.origin, row.source, row.line && 'Line ' + row.line]
          .filter(Boolean)
          .map(markdown)
          .join(' · '),
        '',
        '> ' + markdown(row.quote),
        '',
        markdown(row.rationale),
        '',
      );
      if (row.datatype || row.language)
        lines.push(
          'Value · ' +
            [row.value, row.datatype, row.language].filter(Boolean).map(markdown).join(' · '),
          '',
        );
      if (row.qualification)
        lines.push('Evidence qualification · ' + markdown(row.qualification), '');
      lines.push(
        'Claim · ' + markdown(row.claim),
        '',
        'Revision · ' +
          markdown(row.revision) +
          (row.character_offset ? ' · Character ' + row.character_offset : ''),
        '',
      );
    }
    return lines.join('\n');
  }

  /** @param {string} name @param {string} content @param {string} mime */
  function download(name, content, mime) {
    const url = URL.createObjectURL(new Blob([content], { type: mime + ';charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  return { csv, answer, download, verb };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryQuestionFiles;
