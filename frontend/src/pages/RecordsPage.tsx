import React, { useCallback, useEffect, useState } from 'react';
import { apiFetch, RecordMeta, UserInfo } from '../api/client';

interface AgentRunSummary {
  record_id: string;
  state: string;
  history: string[];
  persisted_claim_ids: number[];
  dropped_ungrounded_claims: number;
  contradictions: Array<{ claim_a_id: number; claim_b_id: number; rationale: string }>;
  syntheses: Array<{ theme: string; summary: string; supporting_claim_ids: number[] }>;
  audit_report: {
    total_redactions: number;
    redactions_by_category: Record<string, number>;
    injection_detected: boolean;
    injection_categories: string[];
  };
}

export const RecordsPage: React.FC<{ user: UserInfo }> = ({ user }) => {
  const [records, setRecords] = useState<RecordMeta[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [lastRun, setLastRun] = useState<AgentRunSummary | null>(null);

  const [rid, setRid] = useState('');
  const [subjectId, setSubjectId] = useState('');
  const [body, setBody] = useState('');
  const [syntheticChecked, setSyntheticChecked] = useState(true);

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<RecordMeta[]>('/api/records');
      setRecords(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load records.');
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const ingest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiFetch('/api/records', {
        method: 'POST',
        body: JSON.stringify({
          id: rid.trim(),
          subject_id: subjectId.trim(),
          body,
          allowed_purposes: ['research'],
          allowed_roles: ['analyst', 'expert', 'community_reviewer'],
          expires_days: 365,
          is_synthetic: syntheticChecked,
        }),
      });
      setNotice(`Record '${rid.trim()}' encrypted and stored.`);
      setRid('');
      setSubjectId('');
      setBody('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ingest denied.');
    }
  };

  const revoke = async (recordId: string) => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<{ withdrawn_claims: number }>(`/api/records/${encodeURIComponent(recordId)}/revoke`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'consent_withdrawn' }),
      });
      setNotice(`Consent revoked for '${recordId}'. Crypto-shredded body and withdrew ${res.withdrawn_claims} claim(s).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Revocation denied.');
    }
  };

  const runAgents = async (recordId: string) => {
    setError(null);
    setNotice(null);
    setRunningId(recordId);
    try {
      const res = await apiFetch<AgentRunSummary>(`/api/agents/run/${encodeURIComponent(recordId)}`, {
        method: 'POST',
        body: JSON.stringify({ purpose: 'research' }),
      });
      setLastRun(res);
      setNotice(
        `Agent pipeline finished for '${recordId}' (${res.state}): ${res.persisted_claim_ids.length} claim(s) persisted, ${res.dropped_ungrounded_claims} ungrounded dropped.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Agent run failed.');
    } finally {
      setRunningId(null);
    }
  };

  return (
    <section aria-labelledby="rec-heading" className="space-y-6">
      <div>
        <h2 id="rec-heading" className="text-xl font-semibold text-slate-900">
          Consented Records
        </h2>
        <p className="text-sm text-slate-600">
          Bodies are AES-256-GCM envelope-encrypted at rest. Revoking consent destroys the per-record key and ciphertext.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {user.role === 'analyst' && (
        <form onSubmit={ingest} className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Upload synthetic record</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              required
              placeholder="Record ID (e.g. r-10)"
              value={rid}
              onChange={(e) => setRid(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
            <input
              required
              placeholder="Pseudonymous Subject ID (e.g. sub-10)"
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <textarea
            required
            rows={2}
            placeholder="Synthetic interview excerpt only…"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={syntheticChecked}
              onChange={(e) => setSyntheticChecked(e.target.checked)}
            />
            I confirm this contains synthetic data only (no real personal data).
          </label>
          <button
            type="submit"
            className="px-4 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-medium"
          >
            Encrypt &amp; ingest record
          </button>
        </form>
      )}

      <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
            <tr>
              <th className="px-4 py-3">Record</th>
              <th className="px-4 py-3">Subject</th>
              <th className="px-4 py-3">Purposes</th>
              <th className="px-4 py-3">Roles</th>
              <th className="px-4 py-3">Status</th>
              {(user.role === 'admin' || user.role === 'analyst') && <th className="px-4 py-3">Action</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {records.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-3 font-mono font-medium">{r.id}</td>
                <td className="px-4 py-3 font-mono text-slate-600">{r.subject_id}</td>
                <td className="px-4 py-3">{r.allowed_purposes.join(', ')}</td>
                <td className="px-4 py-3">{r.allowed_roles.join(', ')}</td>
                <td className="px-4 py-3">
                  {r.revoked ? (
                    <span className="px-2 py-0.5 rounded-full bg-rose-100 text-rose-800 font-medium">revoked</span>
                  ) : r.expired ? (
                    <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-700 font-medium">expired</span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-medium">active</span>
                  )}
                </td>
                {(user.role === 'admin' || user.role === 'analyst') && (
                  <td className="px-4 py-3 space-x-2">
                    {user.role === 'analyst' && !r.revoked && !r.expired && (
                      <button
                        type="button"
                        disabled={runningId === r.id}
                        onClick={() => runAgents(r.id)}
                        className="px-2.5 py-1 rounded border border-teal-700 text-teal-800 hover:bg-teal-50 disabled:opacity-60 font-medium"
                      >
                        {runningId === r.id ? 'Running…' : 'Run agents'}
                      </button>
                    )}
                    {user.role === 'admin' && !r.revoked && (
                      <button
                        type="button"
                        onClick={() => revoke(r.id)}
                        className="px-2.5 py-1 rounded border border-rose-300 text-rose-800 hover:bg-rose-50 font-medium"
                      >
                        Withdraw consent
                      </button>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {lastRun && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2 text-xs">
          <div className="font-semibold text-sm text-slate-900">
            Last agent run: <code>{lastRun.record_id}</code> ({lastRun.state})
          </div>
          <div className="font-mono text-slate-600">{lastRun.history.join(' → ')}</div>
          <div>
            <strong>Privacy audit:</strong> {lastRun.audit_report.total_redactions} redaction(s) · Injection flagged:{' '}
            {lastRun.audit_report.injection_detected
              ? `YES (${lastRun.audit_report.injection_categories.join(', ')})`
              : 'No'}
          </div>
          {lastRun.syntheses.length > 0 && (
            <ul className="list-disc pl-4 text-slate-700 space-y-1">
              {lastRun.syntheses.map((syn, idx) => (
                <li key={idx}>
                  <strong className="uppercase">{syn.theme}:</strong> {syn.summary} (claims:{' '}
                  {syn.supporting_claim_ids.join(', ')})
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
};
