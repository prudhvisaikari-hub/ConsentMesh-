import React, { useCallback, useEffect, useState } from 'react';
import { apiFetch, ExportBatchSummary, LedgerEvent, LedgerVerification, UserInfo } from '../api/client';

export const ExportsLedgerPage: React.FC<{ user: UserInfo }> = ({ user }) => {
  const [exportsList, setExportsList] = useState<ExportBatchSummary[]>([]);
  const [verify, setVerify] = useState<LedgerVerification | null>(null);
  const [events, setEvents] = useState<LedgerEvent[]>([]);
  const [downloadPreview, setDownloadPreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canExports = user.role !== 'community_reviewer';
  const canLedger = user.role === 'admin' || user.role === 'expert';

  const load = useCallback(async () => {
    setError(null);
    if (canExports) {
      try {
        setExportsList(await apiFetch<ExportBatchSummary[]>('/api/exports'));
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Exports unavailable.');
      }
    }
    if (canLedger) {
      try {
        setVerify(await apiFetch<LedgerVerification>('/api/ledger/verify'));
        setEvents(await apiFetch<LedgerEvent[]>('/api/ledger/events'));
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Ledger unavailable.');
      }
    }
  }, [canExports, canLedger]);

  useEffect(() => {
    load();
  }, [load]);

  const requestExport = async () => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<{ id: string }>('/api/exports', {
        method: 'POST',
        body: JSON.stringify({ purpose: 'research' }),
      });
      setNotice(`Export batch ${res.id} requested; awaiting approval.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request denied.');
    }
  };

  const approveExport = async (id: string) => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/exports/${id}/approve`, { method: 'POST' });
      setNotice(`Export batch ${id} approved.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval denied.');
    }
  };

  const downloadExport = async (id: string) => {
    setError(null);
    try {
      const res = await apiFetch<{ omitted_due_to_consent?: number } & Record<string, unknown>>(
        `/api/exports/${id}/download`
      );
      setDownloadPreview(JSON.stringify(res, null, 2));
      if (res.omitted_due_to_consent && res.omitted_due_to_consent > 0) {
        setNotice(`Downloaded batch ${id}: ${res.omitted_due_to_consent} claim(s) omitted due to consent withdrawal/expiry.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download denied.');
    }
  };

  return (
    <section aria-labelledby="exp-heading" className="space-y-6">
      <div>
        <h2 id="exp-heading" className="text-xl font-semibold text-slate-900">
          Exports &amp; Ledger
        </h2>
        <p className="text-sm text-slate-600">
          Exports require separate approval and re-verify consent at download. The ledger stores IDs and salted hashes only.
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

      {canExports && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Export batches</h3>
            {user.role === 'analyst' && (
              <button
                type="button"
                onClick={requestExport}
                className="px-3 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-medium"
              >
                Request export (research)
              </button>
            )}
          </div>

          {exportsList.length === 0 ? (
            <p className="text-xs text-slate-500">No export batches yet.</p>
          ) : (
            <ul className="divide-y divide-slate-200 text-xs">
              {exportsList.map((b) => (
                <li key={b.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono font-semibold">{b.id}</span> · {b.purpose} · {b.claim_count} accepted claim(s) ·{' '}
                    <span className="font-medium">{b.status}</span>
                  </div>
                  <div className="flex gap-2">
                    {b.status === 'pending' && (user.role === 'expert' || user.role === 'admin') && (
                      <button
                        type="button"
                        onClick={() => approveExport(b.id)}
                        className="px-2.5 py-1 rounded bg-teal-700 text-white font-medium"
                      >
                        Approve
                      </button>
                    )}
                    {b.status === 'approved' && (
                      <button
                        type="button"
                        onClick={() => downloadExport(b.id)}
                        className="px-2.5 py-1 rounded border border-slate-300 hover:bg-slate-50 font-medium"
                      >
                        Download JSON
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {downloadPreview && (
            <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg overflow-x-auto max-h-64">
              {downloadPreview}
            </pre>
          )}
        </div>
      )}

      {canLedger && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Hash-chained ledger</h3>
            {verify && (
              <span
                className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${
                  verify.valid
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : 'bg-rose-50 text-rose-800 border-rose-300'
                }`}
              >
                {verify.valid ? `INTACT (${verify.entries} entries)` : `ALTERED: ${verify.reason}`}
              </span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b text-slate-600">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">Actor</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Object</th>
                  <th className="px-3 py-2">Entry hash</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono">
                {events.slice(-12).reverse().map((ev) => (
                  <tr key={ev.seq}>
                    <td className="px-3 py-1.5">{ev.seq}</td>
                    <td className="px-3 py-1.5">{ev.actor_role}</td>
                    <td className="px-3 py-1.5">{ev.action}</td>
                    <td className="px-3 py-1.5">{ev.object_type}:{ev.object_id}</td>
                    <td className="px-3 py-1.5 text-slate-500">{ev.entry_hash.slice(0, 14)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!canExports && !canLedger && (
        <div className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Your role ({user.role}) does not have export or ledger permissions.
        </div>
      )}
    </section>
  );
};
