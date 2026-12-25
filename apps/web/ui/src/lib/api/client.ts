import type { components } from './schema';

type Schemas = components['schemas'];
export type Analysis = Schemas['Analysis'];
export type Segment = Schemas['SegmentOut'];
export type Comparison = Schemas['Comparison'];
export type Config = Schemas['ConfigOut'];
export type Example = Schemas['Example'];
export type AnalyzeRequest = Schemas['AnalyzeRequest'];
export type CompareRequest = Schemas['CompareRequest'];
export type Ticket = Schemas['TicketOut'];
export type Attempt = Schemas['AttemptOut'];
export type SubmitResult = Schemas['SubmitOut'];
export type SubmitRequest = Schemas['SubmitIn'];
export type Results = Schemas['ResultsOut'];

/** A failed API call, with the service's typed error ("payload_too_large", "invalid_request"). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

interface ErrorBody {
  error?: string;
  detail?: unknown;
}

function describe(status: number, body: ErrorBody | null): string {
  if (body?.error === 'payload_too_large' && typeof body.detail === 'string') {
    return `The document is too long: ${body.detail}.`;
  }
  if (body?.error === 'invalid_request' && Array.isArray(body.detail)) {
    const first = body.detail[0] as { msg?: string } | undefined;
    if (first?.msg) return first.msg;
  }
  if (body?.error === 'rate_limited' && typeof body.detail === 'string') {
    return `Too many checks in a row: ${body.detail}.`;
  }
  if (body?.error === 'busy') {
    return 'The demo is busy checking other documents. Try again in a moment.';
  }
  return `The server answered ${status}.`;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    });
  } catch {
    throw new ApiError(0, 'unreachable', 'The Purelane server is not reachable. Is it running?');
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as ErrorBody | null;
    throw new ApiError(
      response.status,
      body?.error ?? 'http_error',
      describe(response.status, body),
    );
  }
  return (await response.json()) as T;
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(body) });

export const api = {
  config: () => request<Config>('/api/config'),
  examples: () => request<Example[]>('/api/examples'),
  analyze: (body: AnalyzeRequest) => post<Analysis>('/api/analyze', body),
  compare: (body: CompareRequest) => post<Comparison>('/api/compare', body),
  redteam: {
    start: (member: string) => post<Ticket>('/api/redteam/start', { member }),
    check: (ticket_id: string, attack: string) =>
      post<{ problems: string[] }>('/api/redteam/check', { ticket_id, attack }),
    submit: (body: SubmitRequest) => post<SubmitResult>('/api/redteam/submit', body),
    attempts: (member: string) =>
      request<Attempt[]>(`/api/redteam/attempts?member=${encodeURIComponent(member)}`),
    results: () => request<Results>('/api/redteam/results'),
    exportUrl: (member: string) => `/api/redteam/export?member=${encodeURIComponent(member)}`,
  },
};
