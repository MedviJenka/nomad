import type { MissionPlan, MissionStatus } from '../types/mission';

/** Versioned API root of the bridge (`just bridge`), e.g. http://localhost:8000/api/v1. */
export const API_URL = (process.env.REACT_APP_API_URL ?? 'http://localhost:8000/api/v1').replace(/\/+$/, '');

/** FastAPI error body: `detail` is a string, or a list of validation errors. */
function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e: { loc?: unknown[]; msg?: string }) => `${(e.loc ?? []).slice(1).join('.')}: ${e.msg ?? 'invalid'}`)
      .join('; ');
  }
  return `Request failed (${status})`;
}

async function request(path: string, init?: RequestInit): Promise<MissionStatus> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error(`Bridge unreachable at ${API_URL} — is \`just bridge\` running?`);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(body, response.status));
  return body as MissionStatus;
}

const post = (path: string, body?: unknown) =>
  request(path, {
    method: 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

export const getMission = () => request('/mission');
export const uploadMission = (plan: MissionPlan) => post('/mission', plan);
export const startMission = () => post('/mission/start');
export const pauseMission = () => post('/mission/pause');
export const goHome = () => post('/mission/home');
