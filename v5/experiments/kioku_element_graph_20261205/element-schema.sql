CREATE TABLE IF NOT EXISTS memory_elements (
  element_id TEXT PRIMARY KEY,
  collection TEXT NOT NULL,
  attribute_id TEXT NOT NULL REFERENCES attributes(attribute_id),
  kind TEXT NOT NULL CHECK (kind IN ('fact','experience','state','emotion','reason','example','speech_act')),
  label TEXT NOT NULL CHECK (length(trim(label)) > 0),
  UNIQUE (collection, attribute_id, kind, label)
);
CREATE TABLE IF NOT EXISTS element_evidence (
  element_id TEXT NOT NULL REFERENCES memory_elements(element_id) ON DELETE CASCADE,
  line_no INTEGER NOT NULL REFERENCES source_lines(line_no),
  start_char INTEGER NOT NULL CHECK (start_char >= 0),
  end_char INTEGER NOT NULL CHECK (end_char > start_char),
  quote TEXT NOT NULL,
  PRIMARY KEY (element_id, line_no, start_char, end_char)
);
CREATE INDEX IF NOT EXISTS element_evidence_by_line ON element_evidence(line_no, start_char);
CREATE INDEX IF NOT EXISTS memory_elements_by_attribute ON memory_elements(attribute_id);
CREATE TABLE IF NOT EXISTS element_relations (
  from_element_id TEXT NOT NULL REFERENCES memory_elements(element_id) ON DELETE CASCADE,
  to_element_id TEXT NOT NULL REFERENCES memory_elements(element_id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('causes','motivates','precedes')),
  CHECK (from_element_id <> to_element_id),
  PRIMARY KEY (from_element_id, to_element_id, kind)
);
