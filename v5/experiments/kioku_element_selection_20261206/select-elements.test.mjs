import assert from 'node:assert/strict';
import test from 'node:test';
import { selectElements } from './select-elements.mjs';

const group = [
  { id:'d' },
  { id:'c' },
  { id:'b', relations:[{ toId:'c', kind:'precedes' }] },
  { id:'a', relations:[{ toId:'b', kind:'causes' }] }
];

test('seed and stable IDs reproduce the same result regardless of input order', () => {
  const first = selectElements(group, 417);
  assert.deepEqual(selectElements([...group].reverse(), 417), first);
  assert.equal(new Set(first.map(step => step.id)).size, group.length);
});

test('explicit links take priority and prerequisites come before their targets', () => {
  for (let seed = 1; seed <= 10; seed++) {
    const result = selectElements(group, seed * 0x9e3779b9 >>> 0);
    const start = result.findIndex(step => step.id === 'a');
    assert.deepEqual(result.slice(start, start + 3), [
      { id:'a', reason:result[start].reason },
      { id:'b', reason:'causes' },
      { id:'c', reason:'precedes' }
    ]);
  }
});

test('a link to another attribute does not select an external element', () => {
  assert.deepEqual(selectElements([{ id:'a', relations:[{ toId:'outside', kind:'motivates' }] }], 0),
    [{ id:'a', reason:'start' }]);
});

test('a cyclic scope is rejected rather than breaking a stored dependency', () => {
  assert.throws(() => selectElements([
    { id:'a', relations:[{ toId:'b', kind:'precedes' }] },
    { id:'b', relations:[{ toId:'a', kind:'causes' }] }
  ], 1), /cycle/);
});

test('duplicate IDs and invalid seeds are rejected', () => {
  assert.throws(() => selectElements([{ id:'a' },{ id:'a' }], 1), /Duplicate/);
  assert.throws(() => selectElements([], -1), /Seed/);
});
