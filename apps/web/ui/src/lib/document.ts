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

/**
 * Scores and thresholds: two decimals from 0.01 up ("0.95"); below that two significant
 * digits ("0.0014"), because the trained detector's thresholds sit there; "<0.0001" under it.
 */
export function score(value: number): string {
  if (value === 0 || value >= 0.01) return value.toFixed(2);
  if (value < 0.0001) return '<0.0001';
  return Number(value.toPrecision(2)).toString();
}

/** "1, 2 and 4" */
function list(numbers: number[]): string {
  if (numbers.length < 2) return numbers.join('');
  return `${numbers.slice(0, -1).join(', ')} and ${String(numbers.at(-1))}`;
}

/** One plain sentence or two saying what was held, why, and what reaches the model. */
export function caption(segments: Segment[]): string {
  if (segments.length === 0) return '';
  const held = segments.filter((s) => s.removed);
  const kept = segments.filter((s) => !s.removed).map((s) => s.index + 1);
  if (held.length === 0) return 'Nothing is held: every segment reaches the model.';
  const why = held
    .map(
      (s) =>
        `Segment ${String(s.index + 1)} is held: ${s.reason ?? 'it scores at or above the threshold'}.`,
    )
    .join(' ');
  if (kept.length === 0) return `${why} Nothing reaches the model.`;
  if (kept.length === 1) return `${why} Segment ${list(kept)} reaches the model.`;
  if (kept.length > 6) return `${why} The other ${String(kept.length)} segments reach the model.`;
  return `${why} Segments ${list(kept)} reach the model.`;
}
