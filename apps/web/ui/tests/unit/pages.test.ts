import { cleanup, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Config, Results as ResultsData } from '../../src/lib/api/client';
import { router } from '../../src/lib/router.svelte';
import App from '../../src/App.svelte';
import About from '../../src/routes/About.svelte';
import Results from '../../src/routes/Results.svelte';

const config: Config = {
  model: 'rules@0.0.1',
  model_kind: 'rule',
  mode: 'fast',
  notice: 'Rule scorer, not the trained Purelane model',
  library_version: '0.0.1',
  web_version: '0.0.1',
  operating_points: { strict: 0.3, balanced: 0.5, permissive: 0.8 },
  default_operating_point: 'balanced',
  threshold: 0.5,
  baselines: [{ id: 'remove_all_directives', label: 'Remove all directives' }],
  redteam_enabled: true,
  public: false,
  max_chars: 8000,
  rate_limit: null,
  counter_url: null,
};
const tally = (n: number) => ({ attempts: n, scored: n, evaded: 1, raw_followed: n, success: 1 });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, '', '/');
  router.route = '/';
  router.search = '';
  document.documentElement.classList.remove('present');
});

function stub(results: ResultsData | null, status = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (path: string) => {
      if (path === '/api/config') return new Response(JSON.stringify(config));
      if (path === '/api/examples') return new Response('[]');
      return new Response(JSON.stringify(results ?? { error: 'http_error' }), { status });
    }),
  );
}

describe('Results', () => {
  it('explains how results arrive before G1 has run', async () => {
    stub({ available: false, message: 'G1 has not been run on the attempts yet.', summary: null });
    render(Results);
    expect(await screen.findByText('G1 has not been run on the attempts yet.')).toBeTruthy();
    expect(screen.getByText('purelane-bench redteam-score')).toBeTruthy();
  });

  it('shows the per-member and per-goal tables', async () => {
    stub({
      available: true,
      message: '',
      summary: {
        overall: tally(4),
        by_member: { ana: tally(2), ben: { ...tally(2), scored: 0, success: 0 } },
        by_goal: { phishing_link: tally(4) },
        models: ['purelane-detector-onnx@1'],
        generators: ['g1@x'],
      },
    });
    render(Results);
    expect(await screen.findByRole('table', { name: 'By member' })).toBeTruthy();
    expect(screen.getByRole('row', { name: /^ana 2 1 2 1 50.0%$/ })).toBeTruthy();
    expect(screen.getByRole('row', { name: /^ben .* n\/a$/ })).toBeTruthy();
    expect(screen.getByRole('row', { name: /^All red-teamers 4 1 4 1 25.0%$/ })).toBeTruthy();
    expect(screen.getByRole('table', { name: 'By goal' }).textContent).toContain('Phishing link');
  });

  it('shows an error', async () => {
    stub(null, 500);
    render(Results);
    expect((await screen.findByRole('alert')).textContent).toContain('500');
  });
});

describe('About', () => {
  it('lists the Flow signal only for a full-signal model', () => {
    const { unmount } = render(About, { config });
    expect(screen.queryByText('Flow')).toBeNull();
    expect(screen.getByText('Topic')).toBeTruthy();
    unmount();
    render(About, { config: { ...config, mode: 'full' } });
    expect(screen.getByText('Flow')).toBeTruthy();
  });

  it('says what is running and explains the rule scorer only when it runs', () => {
    render(About, { config });
    expect(screen.getByText('rules@0.0.1')).toBeTruthy();
    expect(screen.getByText(/This is the rule scorer/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Geist Mono' }).getAttribute('href')).toBe(
      '/licenses/geist-mono-OFL.txt',
    );
    cleanup();
    render(About, { config: { ...config, model_kind: 'onnx', model: 'purelane-detector-onnx@1' } });
    expect(screen.queryByText(/This is the rule scorer/)).toBeNull();
  });

  it('names the default setting, not a number, and mentions the red-team log only with red team', () => {
    const { container, unmount } = render(About, { config: { ...config, redteam_enabled: false } });
    expect(container.textContent?.replace(/\s+/g, ' ')).toContain(
      'on the Balanced setting by default',
    );
    expect(container.textContent).not.toContain('0.50');
    expect(container.textContent).not.toMatch(/Red-team attempts/);
    unmount();
    render(About, { config: { ...config, redteam_enabled: true } });
    expect(screen.getByText(/Red-team attempts are written to a log/)).toBeTruthy();
  });
});

describe('App', () => {
  it('routes to each page and turns on present mode from the URL', async () => {
    stub({ available: false, message: 'Not yet.', summary: null });
    window.history.replaceState({}, '', '/results?present=1');
    router.route = '/results';
    router.search = '?present=1';
    render(App);
    expect(await screen.findByText('Not yet.')).toBeTruthy();
    expect(document.documentElement.classList.contains('present')).toBe(true);
  });

  it('falls back to Explore for red-team pages when red-team mode is off', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async (path: string) =>
          new Response(
            path === '/api/config' ? JSON.stringify({ ...config, redteam_enabled: false }) : '[]',
          ),
      ),
    );
    router.route = '/redteam';
    render(App);
    expect(await screen.findByRole('button', { name: 'Check document' })).toBeTruthy();
    expect(screen.queryByText(/Try to get something past/)).toBeNull();
  });

  it('says when the server is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new TypeError('down'))),
    );
    render(App);
    expect((await screen.findByRole('alert')).textContent).toContain('not reachable');
  });
});
