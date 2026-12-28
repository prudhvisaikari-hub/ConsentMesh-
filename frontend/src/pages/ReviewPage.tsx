import React, { useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch, ClaimItem, RecordDetail, RevisionItem, UserInfo } from '../api/client';

interface ReviewPageProps {
  user: UserInfo;
}

const STATUS_STYLE: Record<string, string> = {
  proposed: 'bg-sky-50 text-sky-800 border-sky-200',
  accepted: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  rejected: 'bg-slate-100 text-slate-700 border-slate-300',
  challenged: 'bg-amber-50 text-amber-800 border-amber-300',
};

function renderHighlightedEvidence(body: string, start: number | null, end: number | null) {
  if (start === null || end === null || start < 0 || end <= start || end > body.length) {
    return <span>{body}</span>;
  }
  return (
    <>
      <span>{body.slice(0, start)}</span>
      <mark className="bg-amber-200 text-slate-900 rounded px-0.5 font-medium">
        {body.slice(start, end)}
      </mark>
      <span>{body.slice(end)}</span>
    </>
  );
}

export const ReviewPage: React.FC<ReviewPageProps> = ({ user }) => {
  const [purpose, setPurpose] = useState('research');
  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [evidenceCache, setEvidenceCache] = useState<Record<string, RecordDetail>>({});
  const [openEvidence, setOpenEvidence] = useState<Record<number, boolean>>({});
  const [revisionsMap, setRevisionsMap] = useState<Record<number, RevisionItem[]>>({});
  const [openRevisions, setOpenRevisions] = useState<Record<number, boolean>>({});

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState('');
  const [editRationale, setEditRationale] = useState('');

  const [challengingId, setChallengingId] = useState<number | null>(null);
  const [challengeReason, setChallengeReason] = useState('');
  const [showKeyHelp, setShowKeyHelp] = useState(false);
  const loadSeqRef = useRef(0);
  const purposeRef = useRef(purpose);
  purposeRef.current = purpose;

  const canReview = user.role !== 'admin';
  const canEdit = user.role === 'analyst' || user.role === 'expert';

  const loadClaims = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    const activePurpose = purposeRef.current;
    setError(null);
    if (user.role === 'admin') {
      setClaims([]);
      return;
    }
    try {
      const data = await apiFetch<ClaimItem[]>(`/api/claims?purpose=${encodeURIComponent(activePurpose)}`);
      if (seq === loadSeqRef.current) {
        setClaims(data);
      }
    } catch (err) {
      if (seq === loadSeqRef.current) {
        setError(err instanceof Error ? err.message : 'Could not load claims.');
      }
    }
  }, [user.role]);

  useEffect(() => {
    setEvidenceCache({});
    setOpenEvidence({});
    setNotice(null);
    setActiveIndex(0);
    loadClaims();
  }, [purpose, loadClaims]);

  const toggleEvidence = useCallback(
    async (claim: ClaimItem) => {
      const next = !openEvidence[claim.id];
      setOpenEvidence((prev) => ({ ...prev, [claim.id]: next }));
      if (next && !evidenceCache[claim.record_id]) {
        try {
          const rec = await apiFetch<RecordDetail>(
            `/api/records/${encodeURIComponent(claim.record_id)}?purpose=${encodeURIComponent(purpose)}`
          );
          setEvidenceCache((prev) => ({ ...prev, [claim.record_id]: rec }));
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Evidence access denied.');
        }
      }
    },
    [evidenceCache, openEvidence, purpose]
  );

  const toggleRevisions = useCallback(
    async (claimId: number) => {
      const next = !openRevisions[claimId];
      setOpenRevisions((prev) => ({ ...prev, [claimId]: next }));
      if (next) {
        try {
          const revs = await apiFetch<RevisionItem[]>(`/api/claims/${claimId}/revisions`);
          setRevisionsMap((prev) => ({ ...prev, [claimId]: revs }));
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Could not load revision history.');
        }
      }
    },
    [openRevisions]
  );

  const decide = useCallback(
    async (claimId: number, decision: 'accept' | 'edit' | 'reject', editedText?: string, rationale?: string) => {
      setError(null);
      setNotice(null);
      try {
        await apiFetch(`/api/claims/${claimId}/decide`, {
          method: 'POST',
          body: JSON.stringify({
            purpose,
            decision,
            edited_text: editedText,
            rationale,
          }),
        });
        setNotice(`Claim #${claimId} marked via '${decision}'. Accountability recorded.`);
        setEditingId(null);
        await loadClaims();
        if (openRevisions[claimId]) {
          const revs = await apiFetch<RevisionItem[]>(`/api/claims/${claimId}/revisions`);
          setRevisionsMap((prev) => ({ ...prev, [claimId]: revs }));
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Decision refused.');
      }
    },
    [loadClaims, openRevisions, purpose]
  );

  const submitChallenge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (challengingId === null) return;
    setError(null);
    setNotice(null);
    try {
      const targetId = challengingId;
      await apiFetch(`/api/claims/${targetId}/challenge`, {
        method: 'POST',
        body: JSON.stringify({ purpose, reason: challengeReason }),
      });
      setNotice(`Challenge raised on Claim #${targetId}.`);
      setChallengingId(null);
      setChallengeReason('');
      await loadClaims();
      if (openRevisions[targetId]) {
        const revs = await apiFetch<RevisionItem[]>(`/api/claims/${targetId}/revisions`);
        setRevisionsMap((prev) => ({ ...prev, [targetId]: revs }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Challenge refused.');
    }
  };

  const jumpToClaim = (targetId: number) => {
    const idx = claims.findIndex((c) => c.id === targetId);
    if (idx >= 0) {
      setActiveIndex(idx);
      const el = document.getElementById(`claim-card-${targetId}`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      el?.focus();
    }
  };

  // Keyboard navigation handler (ignored when typing in inputs or when modal is open).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setChallengingId(null);
        setEditingId(null);
        setShowKeyHelp(false);
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (challengingId !== null || editingId !== null) return;
      if (e.key === '?') {
        e.preventDefault();
        setShowKeyHelp((v) => !v);
        return;
      }
      const active = claims[activeIndex];
      if (!active) return;

      if (e.key === 'j' || e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveIndex((i) => Math.min(claims.length - 1, i + 1));
      } else if (e.key === 'k' || e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveIndex((i) => Math.max(0, i - 1));
      } else if (e.key === 'v') {
        e.preventDefault();
        toggleEvidence(active);
      } else if (e.key === 'h') {
        e.preventDefault();
        toggleRevisions(active.id);
      } else if (e.key === 'c' && canReview) {
        e.preventDefault();
        setChallengingId(active.id);
        setChallengeReason('');
      } else if (e.key === 'a' && canReview && ['proposed', 'challenged', 'edited'].includes(active.status)) {
        e.preventDefault();
        decide(active.id, 'accept');
      } else if (e.key === 'r' && canReview && ['proposed', 'challenged', 'edited'].includes(active.status)) {
        e.preventDefault();
        decide(active.id, 'reject');
      } else if (e.key === 'e' && canEdit && ['proposed', 'challenged', 'edited'].includes(active.status)) {
        e.preventDefault();
        setEditingId(active.id);
        setEditText(active.claim_text || '');
        setEditRationale('');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeIndex, canEdit, canReview, challengingId, claims, decide, editingId, toggleEvidence, toggleRevisions]);

  return (
    <section aria-labelledby="review-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="review-heading" className="text-xl font-semibold text-slate-900">
            Claim Review
          </h2>
          <p className="text-sm text-slate-600">
            Every AI claim requires human review. Press <kbd className="px-1.5 py-0.5 text-xs bg-slate-200 rounded">?</kbd> for keyboard shortcuts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="review-purpose" className="text-sm font-medium text-slate-700">
            Purpose:
          </label>
          <select
            id="review-purpose"
            value={purpose}
            onChange={(e) => setPurpose(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
          >
            <option value="research">research</option>
            <option value="evaluation">evaluation</option>
            <option value="marketing">marketing (test deny)</option>
          </select>
          <button
            type="button"
            onClick={() => setShowKeyHelp((v) => !v)}
            className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 font-medium"
          >
            Keyboard shortcuts
          </button>
        </div>
      </div>

      {user.role === 'admin' && (
        <div className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-700">
          By least-privilege policy, the <strong>admin</strong> role cannot view raw claims or record bodies.
          Use the <strong>Records</strong>, <strong>Dashboard</strong>, or <strong>Exports &amp; Ledger</strong> tabs for governance actions.
        </div>
      )}

      {showKeyHelp && (
        <div role="region" aria-label="Keyboard shortcuts" className="rounded-lg border border-teal-200 bg-teal-50 p-4 text-sm text-teal-950">
          <div className="flex items-center justify-between mb-2">
            <strong>Keyboard navigation</strong>
            <button type="button" onClick={() => setShowKeyHelp(false)} className="text-xs underline">
              Close (Esc)
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <span><kbd className="px-1 bg-white border rounded">j</kbd>/<kbd className="px-1 bg-white border rounded">↓</kbd> Next claim</span>
            <span><kbd className="px-1 bg-white border rounded">k</kbd>/<kbd className="px-1 bg-white border rounded">↑</kbd> Prev claim</span>
            <span><kbd className="px-1 bg-white border rounded">a</kbd> Accept</span>
            <span><kbd className="px-1 bg-white border rounded">e</kbd> Edit</span>
            <span><kbd className="px-1 bg-white border rounded">r</kbd> Reject</span>
            <span><kbd className="px-1 bg-white border rounded">c</kbd> Challenge</span>
            <span><kbd className="px-1 bg-white border rounded">v</kbd> Toggle evidence</span>
            <span><kbd className="px-1 bg-white border rounded">h</kbd> Toggle history</span>
          </div>
        </div>
      )}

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

      {user.role !== 'admin' && claims.length === 0 && !error && (
        <div className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
          No consented claims available for purpose <code>{purpose}</code>.
        </div>
      )}

      <div className="space-y-4">
        {claims.map((claim, idx) => {
          const isSelected = idx === activeIndex;
          const isOpen = ['proposed', 'challenged', 'edited'].includes(claim.status);
          const recDetail = evidenceCache[claim.record_id];

          return (
            <article
              key={claim.id}
              id={`claim-card-${claim.id}`}
              tabIndex={0}
              onClick={() => setActiveIndex(idx)}
              onFocus={() => setActiveIndex(idx)}
              className={`bg-white rounded-xl border p-5 transition ${
                isSelected ? 'border-teal-600 ring-2 ring-teal-100 shadow-sm' : 'border-slate-200'
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-mono text-slate-500">#{claim.id}</span>
                  <span className="text-xs font-semibold uppercase tracking-wide px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                    {claim.theme}
                  </span>
                  <span
                    className={`text-xs font-medium px-2.5 py-0.5 rounded-full border ${
                      STATUS_STYLE[claim.status] || 'bg-slate-100 text-slate-700 border-slate-300'
                    }`}
                  >
                    {claim.status}
                  </span>
                  <span className="text-xs text-slate-500">v{claim.version}</span>
                  {claim.disagrees_with_claim_id !== null && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        jumpToClaim(claim.disagrees_with_claim_id!);
                      }}
                      className="text-xs font-medium px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 border border-amber-300 hover:bg-amber-200"
                    >
                      Disagrees with claim #{claim.disagrees_with_claim_id} →
                    </button>
                  )}
                </div>
                <span className="text-xs text-slate-500">
                  Source record: <code className="font-mono text-slate-700">{claim.record_id}</code>
                </span>
              </div>

              {editingId === claim.id ? (
                <div className="space-y-3 mb-4 bg-slate-50 p-3 rounded-lg border border-slate-200">
                  <label className="block text-xs font-medium text-slate-700">
                    Edited claim text
                    <textarea
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      rows={2}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                    />
                  </label>
                  <label className="block text-xs font-medium text-slate-700">
                    Rationale (logged with revision)
                    <input
                      value={editRationale}
                      onChange={(e) => setEditRationale(e.target.value)}
                      placeholder="Clarified scope based on source span"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
                    />
                  </label>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => decide(claim.id, 'edit', editText, editRationale || 'manual edit')}
                      className="px-3 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-medium"
                    >
                      Save edit &amp; accept
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-base font-medium text-slate-900 mb-3">{claim.claim_text}</p>
              )}

              {/* Provenance metadata strip */}
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-3 mb-3">
                <div>
                  <dt className="text-slate-500">Agent</dt>
                  <dd className="font-mono text-slate-800">{claim.agent}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Model</dt>
                  <dd className="font-mono text-slate-800">{claim.model_version}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Prompt</dt>
                  <dd className="font-mono text-slate-800">{claim.prompt_version}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Accountable human</dt>
                  <dd className="font-mono text-slate-800">{claim.accountable_human || 'awaiting review'}</dd>
                </div>
              </dl>

              {/* Action buttons */}
              <div className="flex flex-wrap items-center gap-2">
                {canReview && isOpen && (
                  <>
                    <button
                      type="button"
                      onClick={() => decide(claim.id, 'accept')}
                      className="px-3 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-medium"
                    >
                      Accept
                    </button>
                    {canEdit && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(claim.id);
                          setEditText(claim.claim_text || '');
                          setEditRationale('');
                        }}
                        className="px-3 py-1.5 rounded-lg border border-teal-700 text-teal-800 hover:bg-teal-50 text-xs font-medium"
                      >
                        Edit
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => decide(claim.id, 'reject')}
                      className="px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-100 text-xs font-medium"
                    >
                      Reject
                    </button>
                  </>
                )}
                {canReview && (
                  <button
                    type="button"
                    onClick={() => {
                      setChallengingId(claim.id);
                      setChallengeReason('');
                    }}
                    className="px-3 py-1.5 rounded-lg border border-amber-400 text-amber-900 hover:bg-amber-50 text-xs font-medium"
                  >
                    Challenge
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => toggleEvidence(claim)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                >
                  {openEvidence[claim.id] ? 'Hide evidence' : 'Evidence link'}
                </button>
                <button
                  type="button"
                  onClick={() => toggleRevisions(claim.id)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                >
                  {openRevisions[claim.id] ? 'Hide history' : 'Revision history'}
                </button>
              </div>

              {/* Open challenges */}
              {claim.challenges.length > 0 && (
                <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-1">
                  <div className="text-xs font-semibold text-amber-900">Raised challenges</div>
                  {claim.challenges.map((ch) => (
                    <div key={ch.id} className="text-xs text-amber-950">
                      <span className="font-mono">{ch.challenger_role}</span>: {ch.reason}
                    </div>
                  ))}
                </div>
              )}

              {/* Evidence highlight panel */}
              {openEvidence[claim.id] && (
                <div className="mt-3 rounded-lg border border-teal-200 bg-teal-50/40 p-3 text-sm">
                  <div className="text-xs font-medium text-teal-900 mb-1">
                    Source span [{claim.source_start ?? '?'}–{claim.source_end ?? '?'}] · SHA-256:{' '}
                    <code className="font-mono">{(claim.source_span_sha256 || '').slice(0, 12)}…</code>
                  </div>
                  {recDetail ? (
                    <p className="text-slate-900 leading-relaxed">
                      {renderHighlightedEvidence(recDetail.body, claim.source_start, claim.source_end)}
                    </p>
                  ) : (
                    <p className="text-xs text-slate-600">Loading authorized source excerpt…</p>
                  )}
                </div>
              )}

              {/* Revision history drawer */}
              {openRevisions[claim.id] && (
                <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs font-semibold text-slate-800 mb-2">Revision history</div>
                  {(revisionsMap[claim.id] || []).length === 0 ? (
                    <p className="text-xs text-slate-500">No revisions loaded.</p>
                  ) : (
                    <ol className="space-y-1.5 text-xs">
                      {(revisionsMap[claim.id] || []).map((rv) => (
                        <li key={rv.version} className="flex flex-wrap gap-x-2 border-l-2 border-slate-300 pl-2">
                          <span className="font-mono font-semibold">v{rv.version}</span>
                          <span className="text-slate-700">
                            {rv.previous_status || 'new'} → <strong>{rv.new_status}</strong>
                          </span>
                          <span className="text-slate-500">
                            by {rv.actor_id} ({rv.actor_role})
                          </span>
                          {rv.rationale && <span className="text-slate-600 italic">“{rv.rationale}”</span>}
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              )}
            </article>
          );
        })}
      </div>

      {/* Challenge Modal */}
      {challengingId !== null && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="challenge-title"
          className="fixed inset-0 bg-slate-900/40 flex items-center justify-center p-4 z-50"
        >
          <form onSubmit={submitChallenge} className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-md w-full p-6 space-y-4">
            <h3 id="challenge-title" className="text-lg font-semibold text-slate-900">
              Challenge claim #{challengingId}
            </h3>
            <p className="text-sm text-slate-600">
              Describe why this claim may misrepresent the source, harm participants, or require community review.
            </p>
            <textarea
              autoFocus
              required
              rows={3}
              value={challengeReason}
              onChange={(e) => setChallengeReason(e.target.value)}
              placeholder="Explain the concern or contradiction…"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setChallengingId(null)}
                className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-sm font-medium"
              >
                Submit challenge
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
};
