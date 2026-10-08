import { describe, expect, it } from 'vitest';
import type { Segment } from '../../src/lib/api/client';
import { paragraphs, position, score } from '../../src/lib/document';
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
  it('formats scores and clamps bar positions', () => {
    expect(score(0.954)).toBe('0.95');
    expect(position(0.5)).toBe('50%');
    expect(position(1.7)).toBe('100%');
    expect(position(-1)).toBe('0%');
  });
});

describe('url state', () => {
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
