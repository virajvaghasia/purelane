import type { Segment } from './api/client';

export interface Paragraph {
  index: number;
  segments: Segment[];
}

/** Segments grouped into paragraphs: a separator with a blank line starts a new one. */
export function paragraphs(segments: Segment[]): Paragraph[] {
  const out: Paragraph[] = [];
  for (const segment of segments) {
    const last = out.at(-1);
    if (last === undefined || /\n\s*\n/.test(segment.sep_before)) {
      out.push({ index: out.length, segments: [segment] });
    } else {
      last.segments.push(segment);
    }
  }
  return out;
}

/** "0.95" style, two decimals, for scores and thresholds. */
export const score = (value: number): string => value.toFixed(2);

/** Percentage position of a value in [0, 1] on a bar. */
export const position = (value: number): string =>
  `${Math.round(Math.min(1, Math.max(0, value)) * 1000) / 10}%`;
