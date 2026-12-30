import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import favicon from '../../public/favicon.svg?raw';
import type { Config } from '../../src/lib/api/client';
import SiteHeader from '../../src/lib/components/SiteHeader.svelte';
import { navigate, replaceSearch, router, showHomeInAddress } from '../../src/lib/router.svelte';

const config = {
  notice: 'Rule scorer, not the trained Purelane model',
  redteam_enabled: false,
} as Config;

afterEach(() => {
  cleanup();
  window.history.replaceState({}, '', '/');
  router.route = '/';
  router.search = '';
});

describe('router', () => {
  it('navigates to known routes, falls back to Explore, and follows the back button', () => {
    navigate('/compare?x=1');
    expect(router.route).toBe('/compare');
    expect(router.search).toBe('?x=1');
    navigate('/nowhere');
    expect(router.route).toBe('/');
    replaceSearch('?example=a');
    expect(window.location.search).toBe('?example=a');
    window.history.replaceState({}, '', '/about');
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect(router.route).toBe('/about');
  });
});

describe('showHomeInAddress', () => {
  it('puts / in the address bar and keeps the query string', () => {
    window.history.replaceState({}, '', '/results?example=a');
    router.route = '/results';
    showHomeInAddress();
    expect(window.location.pathname).toBe('/');
    expect(window.location.search).toBe('?example=a');
    expect(router.route).toBe('/');
    showHomeInAddress(); // already home: nothing changes
    expect(window.location.pathname).toBe('/');
  });
});

describe('SiteHeader', () => {
  it('shows the rule-scorer notice and marks the current page', async () => {
    render(SiteHeader, { config });
    expect(screen.getByText('Rule scorer').parentElement?.textContent).toBe(
      'Rule scorer, not the trained Purelane model',
    );
    expect(screen.getByRole('link', { name: 'why' }).getAttribute('href')).toBe('/about');
    expect(screen.queryByRole('link', { name: 'Red team' })).toBeNull();
    const compare = screen.getByRole('link', { name: 'Compare' });
    await fireEvent.click(compare);
    expect(router.route).toBe('/compare');
    expect(compare.getAttribute('aria-current')).toBe('page');
    await fireEvent.click(screen.getByRole('link', { name: 'Explore' }), { ctrlKey: true });
    expect(router.route).toBe('/compare'); // a modified click is left to the browser
  });

  it('lists the red-team pages only when enabled, and hides the notice for a trained model', () => {
    render(SiteHeader, { config: { ...config, notice: null, redteam_enabled: true } });
    expect(screen.getByRole('link', { name: 'Red team' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Results' })).toBeTruthy();
    expect(screen.queryByText(/Rule scorer/)).toBeNull();
  });

  it('renders before the config arrives', () => {
    render(SiteHeader, { config: null });
    expect(screen.getByRole('link', { name: 'About' })).toBeTruthy();
  });

  it('links to the source, and shows the same mark as the browser tab', () => {
    const { container } = render(SiteHeader, { config });
    expect(screen.getByRole('link', { name: 'Source on GitHub' }).getAttribute('href')).toBe(
      'https://github.com/virajvaghasia/purelane',
    );
    const shapes = (svg: string) =>
      [...svg.matchAll(/<rect ([^>]*?)\/?>/g)].map((m) => m[1]?.trim());
    const mark = container.querySelector('.mark svg')?.innerHTML ?? '';
    expect(shapes(mark)).toEqual(shapes(favicon));
  });
});
