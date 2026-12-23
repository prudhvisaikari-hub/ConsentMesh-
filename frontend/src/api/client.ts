export type UserRole = 'analyst' | 'expert' | 'community_reviewer' | 'admin';

export interface UserInfo {
  id: string;
  username: string;
  role: UserRole;
}

export interface ClaimChallenge {
  id: number;
  challenger_id: string;
  challenger_role: string;
  reason: string;
  status: string;
}

export interface ClaimItem {
  id: number;
  record_id: string;
  theme: string;
  claim_text: string | null;
  source_start: number | null;
  source_end: number | null;
  source_excerpt: string | null;
  source_span_sha256: string | null;
  agent: string;
  model_version: string;
  prompt_version: string;
  status: string;
  accountable_human: string | null;
  version: number;
  disagrees_with_claim_id: number | null;
  challenges: ClaimChallenge[];
}

export interface RevisionItem {
  version: number;
  previous_status: string | null;
  new_status: string;
  previous_text: string | null;
  new_text: string | null;
  actor_id: string;
  actor_role: string;
  rationale: string | null;
  created_at: string;
}

export interface RecordMeta {
  id: string;
  subject_id: string;
  allowed_purposes: string[];
  allowed_roles: string[];
  expires_at: string;
  expired: boolean;
  revoked: boolean;
  is_synthetic: boolean;
  body_sha256: string | null;
}

export interface RecordDetail {
  id: string;
  subject_id: string;
  purpose: string;
  body: string;
  body_sha256: string | null;
}

export interface DashboardSummary {
  suppression_threshold: number;
  records: {
    total: number | string;
    active: number | string;
    revoked: number | string;
  };
  claims_by_theme: Record<string, number | string>;
  claims_by_status: Record<string, number | string>;
  claims_by_agent: Record<string, number | string>;
}

export interface ExportBatchSummary {
  id: string;
  purpose: string;
  requested_by: string;
  status: string;
  approved_by: string | null;
  claim_count: number;
  created_at: string;
}

export interface LedgerVerification {
  valid: boolean;
  reason: string;
  entries: number;
  head_seq: number;
  head_hash: string;
}

export interface LedgerEvent {
  seq: number;
  ts: string;
  actor_id: string;
  actor_role: string;
  action: string;
  object_type: string;
  object_id: string;
  purpose: string | null;
  payload_sha256: string;
  entry_hash: string;
}

function getCookie(name: string): string {
  const match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
  return match ? decodeURIComponent(match[1]) : '';
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((init.headers as Record<string, string>) || {}),
  };
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCookie('cm_csrf');
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }

  const resp = await fetch(path, {
    ...init,
    credentials: 'include',
    headers,
  });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}
