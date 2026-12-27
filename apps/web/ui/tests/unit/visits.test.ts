import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { count, source, startCounting } from '../../src/lib/visits';

const fetched = vi.fn(() => Promise.resolve(new Response()));
const sent = (i: number) => new URL((fetched.mock.calls as unknown as [string][])[i]![0]);

beforeEach(() => {
  fetched.mockClear();
  vi.stubGlobal('fetch', fetched);
});
afterEach(() => {
  startCounting(null);
  vi.unstubAllGlobals();
  window.history.replaceState({}, '', '/');
});

describe('visit counter', () => {
  it('sends nothing unless a counter is configured', () => {
    startCounting(undefined);
    count('/');
    expect(fetched).not.toHaveBeenCalled();
  });

  it('sends the page, the source of the first page only, and nothing from the address', () => {
    window.history.replaceState({}, '', '/?example=secret&ref=linkedin');
    startCounting('https://x.goatcounter.com/count');
    count('/');
    count('/about');
    count('check-own-text');
    expect([0, 1, 2].map((i) => sent(i).searchParams.get('p'))).toEqual([
      '/',
      '/about',
      'check-own-text',
    ]);
    expect([0, 1, 2].map((i) => sent(i).searchParams.get('r'))).toEqual(['linkedin', null, null]);
    expect(sent(2).searchParams.get('e')).toBe('true');
    expect([...sent(0).searchParams.keys()].sort()).toEqual(['p', 'r', 'rnd', 's']);
    expect(sent(0).href).not.toContain('secret');
  });

  it('keeps going when the counter is blocked', async () => {
    fetched.mockImplementationOnce(() => Promise.reject(new TypeError('blocked')));
    startCounting('https://x.goatcounter.com/count');
    expect(() => count('/')).not.toThrow();
    await Promise.resolve();
  });

  it('names a source by tag or origin, never by path', () => {
    const own = 'https://demo.example';
    expect(source('?ref=linkedin', '', own)).toBe('linkedin');
    expect(source('?ref=<b>', 'https://news.example/item?id=1', own)).toBe('https://news.example');
    expect(source('', 'https://demo.example/about', own)).toBe('');
    expect(source('', '', own)).toBe('');
  });
});
