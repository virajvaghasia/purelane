/** Explore's state mirrored in the URL, so a slide can link to an exact view. */
export interface ViewState {
  example: string | null;
  op: string | null;
  t: number | null;
}

export function readState(search: string): ViewState {
  const q = new URLSearchParams(search);
  const t = q.get('t');
  const parsed = t === null ? NaN : Number(t);
  return {
    example: q.get('example'),
    op: q.get('op'),
    t: Number.isFinite(parsed) && parsed >= 0 && parsed <= 1 ? parsed : null,
  };
}

/** The state as a query string; other parameters already in `current` (such as present=1)
 * are kept. */
export function writeState(state: ViewState, current = ''): string {
  const q = new URLSearchParams(current);
  for (const key of ['example', 'op', 't']) q.delete(key);
  if (state.example) q.set('example', state.example);
  if (state.t !== null) q.set('t', state.t.toFixed(2));
  else if (state.op) q.set('op', state.op);
  const s = q.toString();
  return s ? `?${s}` : '';
}
