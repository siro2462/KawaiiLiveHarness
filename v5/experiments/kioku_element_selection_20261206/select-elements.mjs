const relationKinds = new Set(['causes', 'motivates', 'precedes']);

function compareId(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

function createRandom(seed) {
  let state = Math.imul(seed, 0x9e3779b9) >>> 0 || 0x6d2b79f5;
  return function next() {
    state ^= state << 13;
    state ^= state >>> 17;
    state ^= state << 5;
    return (state >>> 0) / 0x100000000;
  };
}

/**
 * Select each element of one attribute once. Input needs only stable IDs and
 * explicit directed relations. Source positions and text are absent.
 */
export function selectElements(elements, seed) {
  if (!Number.isInteger(seed) || seed < 0 || seed > 0xffffffff) {
    throw new RangeError('Seed must be an unsigned 32-bit integer.');
  }
  const ids = elements.map(({ id }) => id).sort(compareId);
  const prerequisites = new Map(ids.map(id => [id, new Set()]));
  const successors = new Map();
  if (ids.length !== prerequisites.size) throw new Error('Duplicate element ID.');
  for (const { id, relations = [] } of elements) {
    const links = new Map();
    for (const { toId, kind } of [...relations].sort((a, b) => compareId(a.kind, b.kind))) {
      if (!prerequisites.has(toId)) continue;
      if (!relationKinds.has(kind)) throw new Error('Invalid relation kind: ' + kind);
      prerequisites.get(toId).add(id);
      if (!links.has(toId)) links.set(toId, kind);
    }
    successors.set(id, links);
  }

  const random = createRandom(seed);
  const selected = new Set();
  const steps = [];
  while (steps.length < ids.length) {
    const ready = ids.filter(id => !selected.has(id) &&
      [...prerequisites.get(id)].every(parent => selected.has(parent)));
    if (!ready.length) throw new Error('Element relations contain a cycle.');
    const previous = steps.at(-1)?.id;
    const direct = successors.get(previous);
    const linked = ready.filter(id => direct?.has(id));
    const candidates = linked.length ? linked : ready;
    const id = candidates[Math.floor(random() * candidates.length)];
    steps.push({
      id,
      reason: direct?.get(id) ?? (previous === undefined ? 'start' : 'draw')
    });
    selected.add(id);
  }
  return steps;
}
