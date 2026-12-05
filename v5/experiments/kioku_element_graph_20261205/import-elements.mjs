import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';

const [dbPath, inputPath] = process.argv.slice(2);
if (!dbPath || !inputPath) throw new Error('Usage: node src/import-elements.mjs <database> <annotations.json>');

const input = JSON.parse(readFileSync(inputPath, 'utf8'));
const db = new DatabaseSync(dbPath, { enableForeignKeyConstraints: true });
try {
  db.exec('BEGIN IMMEDIATE');
  db.exec(readFileSync(new URL('./element-schema.sql', import.meta.url), 'utf8'));
  const document = db.prepare('SELECT sha256, transcript_utf8 FROM source_document').get();
  if (input.sourceSha256 !== document?.sha256 ||
      createHash('sha256').update(document.transcript_utf8).digest('hex') !== input.sourceSha256) {
    throw new Error('Annotations and source transcript fingerprints differ');
  }
  if (!/^[a-z0-9-]+$/.test(input.collection) || !input.elements?.length) {
    throw new Error('Missing collection or elements');
  }

  db.prepare('DELETE FROM memory_elements WHERE collection = ?').run(input.collection);
  const insertElement = db.prepare('INSERT INTO memory_elements VALUES (?, ?, ?, ?, ?)');
  const insertEvidence = db.prepare('INSERT INTO element_evidence VALUES (?, ?, ?, ?, ?)');
  const elementIds = new Map();
  const source = db.prepare("SELECT text FROM source_lines WHERE line_no = ? AND kind = 'speech'");
  let spanCount = 0;
  for (const { attributeId, kind, label, evidence } of input.elements) {
    const reference = JSON.stringify([attributeId, kind, label]);
    const key = createHash('sha256').update(reference).digest('hex').slice(0, 20);
    const id = `${input.collection}-${key}`;
    if (!evidence?.length) throw new Error('Missing evidence for ' + id);
    insertElement.run(id, input.collection, attributeId, kind, label);
    elementIds.set(reference,id);
    for (const { line, quote, start } of evidence) {
      const raw = source.get(line)?.text;
      const offset = start ?? raw?.indexOf(quote);
      if (!quote?.trim() || !Number.isInteger(offset) || offset < 0 ||
          raw?.slice(offset, offset + quote.length) !== quote ||
          (start === undefined && raw.indexOf(quote, offset + 1) >= 0)) {
        throw new Error(`Unresolved evidence for ${id} on L${line}.`);
      }
      insertEvidence.run(id, line, offset, offset + quote.length, quote);
      spanCount++;
    }
  }
  const insertRelation = db.prepare('INSERT INTO element_relations VALUES (?, ?, ?)');
  for (const { from, to, kind } of input.relations ?? []) {
    insertRelation.run(elementIds.get(JSON.stringify(from)), elementIds.get(JSON.stringify(to)), kind);
  }
  db.exec('COMMIT');
  console.log(JSON.stringify({ collection: input.collection, elements: input.elements.length, spans: spanCount, relations: input.relations?.length ?? 0 }));
} finally {
  db.close();
}
