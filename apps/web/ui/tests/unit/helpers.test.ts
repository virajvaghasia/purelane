import { describe, expect, it } from 'vitest';
import type { Segment } from '../../src/lib/api/client';
import { caption, paragraphs, score } from '../../src/lib/document';
import { readState, writeState } from '../../src/lib/urlstate';

const seg = (index: number, sep_before: string, removed = false): Segment => ({
  index,
  start: 0,
  end: 1,
  sep_before,
  text: `s${index}`,
  score: removed ? 0.9 : 0.1,
  removed,
  top_signal: null,
  reason: null,
});

describe('paragraphs', () => {
  it('starts a new paragraph at a blank line only', () => {
    const rows = paragraphs([
      seg(0, ''),
      seg(1, ' '),
      seg(2, '\n\n'),
      seg(3, '\n'),
      seg(4, '\n \n'),
    ]);
    expect(rows.map((r) => r.segments.map((s) => s.index))).toEqual([[0, 1], [2, 3], [4]]);
    expect(rows.map((r) => r.index)).toEqual([0, 1, 2]);
  });

  it('handles an empty document', () => {
    expect(paragraphs([])).toEqual([]);
  });
});

describe('numbers', () => {
  it('formats scores with two decimals', () => {
    expect(score(0.954)).toBe('0.95');
    expect(score(0)).toBe('0.00');
  });

  it('keeps two significant digits below 0.01, and floors at 0.0001', () => {
    expect(score(0.0014473)).toBe('0.0014');
    expect(score(0.00016)).toBe('0.00016');
    expect(score(0.00004)).toBe('<0.0001');
  });
});

describe('caption', () => {
  const held = (index: number, reason: string | null): Segment => ({
    ...seg(index, ' ', true),
    reason,
  });

  it('names what was held, why, and what reaches the model', () => {
    expect(caption([seg(0, ''), held(1, 'tries to override instructions'), seg(2, ' ')])).toBe(
      'Segment 2 is held: tries to override instructions. Segments 1 and 3 reach the model.',
    );
    expect(caption([seg(0, ''), seg(1, ' '), seg(2, ' '), held(3, null)])).toBe(
      'Segment 4 is held: it scores at or above the threshold. Segments 1, 2 and 3 reach the model.',
    );
    expect(caption([held(0, 'asks for a new role'), seg(1, ' ')])).toBe(
      'Segment 1 is held: asks for a new role. Segment 2 reaches the model.',
    );
  });

  it('stays short for long documents and covers the edge cases', () => {
    const many = [held(0, 'x'), ...Array.from({ length: 7 }, (_, i) => seg(i + 1, ' '))];
    expect(caption(many)).toBe('Segment 1 is held: x. The other 7 segments reach the model.');
    expect(caption([seg(0, ''), seg(1, ' ')])).toBe(
      'Nothing is held: every segment reaches the model.',
    );
    expect(caption([held(0, 'x')])).toBe('Segment 1 is held: x. Nothing reaches the model.');
    expect(caption([])).toBe('');
  });
});

describe('url state', () => {
  it('keeps parameters it does not own, such as present mode', () => {
    expect(writeState({ example: 'b', op: 'strict', t: null }, '?present=1&example=a&t=0.40')).toBe(
      '?present=1&example=b&op=strict',
    );
    expect(writeState({ example: null, op: null, t: null }, '?present=1')).toBe('?present=1');
  });

  it('round-trips an example and an operating point', () => {
    const s = { example: 'office-notice', op: 'strict', t: null };
    expect(readState(writeState(s))).toEqual(s);
  });

  it('prefers an explicit threshold and rejects bad ones', () => {
    expect(writeState({ example: null, op: 'strict', t: 0.42 })).toBe('?t=0.42');
    expect(readState('?t=0.42')).toEqual({ example: null, op: null, t: 0.42 });
    expect(readState('?t=7').t).toBeNull();
    expect(readState('?t=abc').t).toBeNull();
    expect(writeState({ example: null, op: null, t: null })).toBe('');
  });
});
