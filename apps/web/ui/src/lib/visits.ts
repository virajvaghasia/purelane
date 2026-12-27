/** The visit counter (GoatCounter), written here instead of loading its script: no third-party
 * code runs on the page, and only what is listed below is sent. Never the document, never the
 * query string. Without a configured counter nothing is sent at all. */
export type Counted = '/' | '/compare' | '/about' | 'check-example' | 'check-own-text';

let endpoint: string | null = null;
let landed = false;

/** Where the visitor came from: a `?ref=linkedin` tag on the link they followed (apps often
 * hide the referring site), else the other site's origin, without its path. */
export function source(search: string, referrer: string, own: string): string {
  const tag = new URLSearchParams(search).get('ref');
  if (tag && /^[a-z0-9-]{1,24}$/.test(tag)) return tag;
  try {
    const origin = new URL(referrer).origin;
    return origin === own || origin === 'null' ? '' : origin;
  } catch {
    return '';
  }
}

export function startCounting(url: string | null | undefined): void {
  endpoint = url ?? null;
  landed = false;
}

export function count(what: Counted): void {
  if (!endpoint || navigator.webdriver) return;
  const q = new URLSearchParams({ p: what, s: String(window.screen.width) });
  if (what.startsWith('check-')) {
    q.set('e', 'true');
  } else if (!landed) {
    // Only the first page of a visit has a source; later pages are our own links.
    const from = source(window.location.search, document.referrer, window.location.origin);
    if (from) q.set('r', from);
    landed = true;
  }
  q.set('rnd', Math.random().toString(36).slice(2, 7));
  // A blocked or failed count must never show up in the page.
  void fetch(`${endpoint}?${q}`, {
    mode: 'no-cors',
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
    keepalive: true,
  }).catch(() => undefined);
}
