import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../../src/lib/api/client';

function respond(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status }));
}

afterEach(() => vi.unstubAllGlobals());

describe('api client', () => {
  it('posts JSON and returns the body', async () => {
    const fetch = respond(200, { text: 'ok' });
    vi.stubGlobal('fetch', fetch);
    await expect(api.analyze({ text: 'x' })).resolves.toEqual({ text: 'ok' });
    const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe('/api/analyze');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({ text: 'x' });
  });

  it('turns the service errors into readable messages', async () => {
    vi.stubGlobal(
      'fetch',
      respond(413, { error: 'payload_too_large', detail: 'at most 8000 characters per passage' }),
    );
    await expect(api.analyze({ text: 'x' })).rejects.toMatchObject({
      status: 413,
      code: 'payload_too_large',
      message: 'The document is too long: at most 8000 characters per passage.',
    });
    vi.stubGlobal(
      'fetch',
      respond(422, { error: 'invalid_request', detail: [{ msg: 'unknown operating_point' }] }),
    );
    await expect(api.analyze({ text: 'x' })).rejects.toMatchObject({
      code: 'invalid_request',
      message: 'unknown operating_point',
    });
    vi.stubGlobal(
      'fetch',
      respond(429, {
        error: 'rate_limited',
        detail: 'at most 20 checks a minute; try again in 12 s',
      }),
    );
    await expect(api.analyze({ text: 'x' })).rejects.toMatchObject({
      status: 429,
      code: 'rate_limited',
      message: 'Too many checks in a row: at most 20 checks a minute; try again in 12 s.',
    });
    vi.stubGlobal('fetch', respond(429, { error: 'busy', detail: 'x' }));
    await expect(api.analyze({ text: 'x' })).rejects.toMatchObject({
      code: 'busy',
      message: 'The demo is busy checking other documents. Try again in a moment.',
    });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('oops', { status: 500 })),
    );
    await expect(api.config()).rejects.toMatchObject({
      code: 'http_error',
      message: 'The server answered 500.',
    });
  });

  it('says when the server is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new TypeError('failed'))),
    );
    const error = await api.examples().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('unreachable');
  });
});
