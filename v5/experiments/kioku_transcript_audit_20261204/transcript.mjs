const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ENTITIES[char]);
}

function lineLink(number) {
  return `<a href="#L${number}">L${number}</a>`;
}

function markedText(text, evidence, gap) {
  const stops = new Set([0, text.length]);
  for (const span of evidence) {
    stops.add(span.offset);
    stops.add(span.end);
  }
  if (gap) {
    stops.add(gap.offset);
    stops.add(gap.end);
  }
  const boundaries = [...stops].sort((a, b) => a - b);
  let body = '';
  for (let i = 1; i < boundaries.length; i++) {
    const start = boundaries[i - 1];
    const end = boundaries[i];
    let part = escapeHtml(text.slice(start, end));
    const labels = evidence.filter((span) => span.offset <= start && end <= span.end)
      .map((span) => span.label);
    if (labels.length) {
      const title = escapeHtml([...new Set(labels)].join(' ／ '));
      part = `<mark title="${title}">${part}</mark>`;
    }
    if (gap?.offset <= start && end <= gap.end) part = `<u>${part}</u>`;
    body += part;
  }
  return body;
}

function renderLine(row, evidence, note) {
  const gap = note?.excerpt ? { offset: row.text.indexOf(note.excerpt) } : null;
  if (gap) {
    if (gap.offset < 0) throw new Error(`Invalid review excerpt on L${row.number}`);
    gap.end = gap.offset + note.excerpt.length;
  }
  const number = row.number;
  const noteHtml = note
    ? `<br><small><strong>${escapeHtml(note.label)}</strong> ${escapeHtml(note.text)}</small>`
    : '';
  return `<div class="source-row ${escapeHtml(row.kind)}" id="L${number}">
    <a class="line-no" href="#L${number}">L${number}</a>
    <span class="line-text"><span data-source-line="${number}">${markedText(row.text, evidence, gap)}</span>${noteHtml}</span>
  </div>`;
}

function renderCore(core, notes) {
  const labels = new Map(core.attributes.map(({ id, label }) => [id, label]));
  const evidenceByLine = new Map();
  const linesByAttribute = new Map();
  for (const { attributeId, number, keyword, offset } of core.evidence) {
    if (!evidenceByLine.has(number)) evidenceByLine.set(number, []);
    const end = offset + keyword.length;
    evidenceByLine.get(number).push({ offset, end, label: labels.get(attributeId) });
    if (!linesByAttribute.has(attributeId)) linesByAttribute.set(attributeId, new Set());
    linesByAttribute.get(attributeId).add(number);
  }
  const attributes = core.attributes.map(({ id, label }) => {
    const links = [...(linesByAttribute.get(id) ?? [])].map(lineLink).join('、');
    return `<li data-attribute="${escapeHtml(id)}">${escapeHtml(label)} <small>${links}</small></li>`;
  });
  const rows = core.lines.map((row) => renderLine(row, evidenceByLine.get(row.number) ?? [], notes.get(row.number)));
  return `<section class="source-header" id="core-${escapeHtml(core.id)}">
    <h2>${escapeHtml(core.label)} <small>L${core.start}–L${core.end}</small></h2>
    <details>
      <summary>属性と根拠行（${core.attributes.length}件）</summary>
      <ul>${attributes.join('')}</ul>
    </details>
    ${rows.join('\n')}
  </section>`;
}

function indexNotes(notes) {
  return notes.map(({ line, text }) => `<li>${lineLink(line)} ${escapeHtml(text)}</li>`).join('');
}

function renderReview(review) {
  if (!review) return '<p>このDBに対応する未収録レビューはありません。</p>';
  const counts = review.unlinkedCounts;
  return `<p>黄色はDBに登録された属性の根拠語句、<u>下線</u>は意味のある未収録箇所です。
    一部記録済みの行にも、別の意味が残っていれば下線が付きます。</p>
  <details id="gaps">
    <summary>未収録の一覧（${review.gaps.length}件）</summary>
    <ol>${indexNotes(review.gaps)}</ol>
  </details>
  <details id="unclear">
    <summary>文字起こしや話者が曖昧な箇所（${review.unclear.length}件）</summary>
    <ul>${indexNotes(review.unclear)}</ul>
  </details>
  <p><small>DBの直接リンクがない発話 ${counts.total}行の内訳は、
    未収録が${counts.gap}行、別の行で拾った内容の言い直しや補足が${counts.covered}行、
    相づち・お礼・つなぎなどが${counts.interaction}行、読解保留が${counts.unclear}行。</small></p>`;
}

export function renderTranscript(cores, review) {
  const rows = cores.flatMap((core) => core.lines);
  const speech = rows.filter((row) => row.kind === 'speech').length;
  const numberOfAttributes = cores.reduce((sum, core) => sum + core.attributes.length, 0);
  const notes = new Map();
  for (const item of review?.gaps ?? []) {
    notes.set(item.line, { ...item, label: item.linked ? '一部未収録' : '未収録' });
  }
  for (const item of review?.unclear ?? []) notes.set(item.line, { ...item, label: '読解保留' });
  const nav = cores.map(({ id, label }) => `<a href="#core-${escapeHtml(id)}">${escapeHtml(label)}</a>`).join('　');
  return `<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Kioku — 原文の全文照合</title>
  <link rel="stylesheet" href="/styles.css">
</head>
<body>
  <header class="topbar" id="top">
    <h1>Kioku 全文照合</h1><a href="/">話題グラフ</a>
  </header>
  <main>
    <section class="source-header">
      <p>原文 ${rows.length}行・発話 ${speech}行・コア ${cores.length}件・属性 ${numberOfAttributes}件</p>
      ${renderReview(review)}
      <nav aria-label="コア話題">${nav}　${lineLink(rows.at(-1).number)}（末尾）</nav>
    </section>
    ${cores.map((core) => renderCore(core, notes)).join('\n')}
    <p class="source-header"><a href="#top">先頭に戻る</a></p>
  </main>
</body>
</html>`;
}
