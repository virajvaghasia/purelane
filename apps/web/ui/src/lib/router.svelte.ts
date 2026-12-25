/** A tiny history router: the backend serves index.html for every non-API path. */
export const routes = ['/', '/compare', '/redteam', '/results', '/about'] as const;
export type Route = (typeof routes)[number];

function current(): Route {
  const path = window.location.pathname.replace(/\/+$/, '') || '/';
  return (routes as readonly string[]).includes(path) ? (path as Route) : '/';
}

/** Show `/` in the address bar when the page shown is Explore for an unknown or unavailable
 * path, so the address always names the page on screen (the query string is kept). */
export function showHomeInAddress(): void {
  if (window.location.pathname !== '/') {
    window.history.replaceState({}, '', `/${window.location.search}`);
    router.route = '/';
  }
}

export const router = $state({ route: current(), search: window.location.search });

export function navigate(to: string): void {
  const query = to.includes('?') ? to.slice(to.indexOf('?')) : '';
  window.history.pushState({}, '', to);
  router.route = current();
  router.search = query;
  window.scrollTo(0, 0);
}

export function replaceSearch(search: string): void {
  window.history.replaceState({}, '', `${window.location.pathname}${search}`);
  router.search = search;
}

window.addEventListener('popstate', () => {
  router.route = current();
  router.search = window.location.search;
});
