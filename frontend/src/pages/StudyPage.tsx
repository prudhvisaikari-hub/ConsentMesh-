import React, { useRef, useState } from 'react';
import { apiFetch, UserInfo } from '../api/client';

interface ConditionMeta {
  label: string;
  agent_mode: string;
  show_provenance: boolean;
  show_multi_agent: boolean;
}

interface StudySessionInfo {
  session_id: string;
  participant_id: string;
  order_code: string;
  condition_order: string[];
  dataset_order: string[];
  base_model: string;
  conditions: Record<string, ConditionMeta>;
}

interface StudyItem {
  id: string;
  excerpt: string;
  suggested_theme: string;
  suggested_claim: string;
  base_model: string;
  provenance?: {
    agent: string;
    model_version: string;
    prompt_version: string;
    source_start: number;
    source_end: number;
    source_excerpt: string;
    source_span_sha256: string;
    privacy_status: string;
  };
  multi_agent?: {
    agents: string[];
    peer_note: string;
  };
}

interface TaskPayload {
  session_id: string;
  participant_id: string;
  position: number;
  condition: string;
  condition_meta: ConditionMeta;
  dataset_id: string;
  base_model: string;
  items: StudyItem[];
}

export const StudyPage: React.FC<{ user: UserInfo }> = ({ user }) => {
  const [participantId, setParticipantId] = useState('P01');
  const [session, setSession] = useState<StudySessionInfo | null>(null);
  const [task, setTask] = useState<TaskPayload | null>(null);
  const [itemIdx, setItemIdx] = useState(0);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [challenged, setChallenged] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const itemStartRef = useRef<number>(performance.now());

  const canExportCsv = user.role !== 'community_reviewer';

  const loadPosition = async (sid: string, pos: number) => {
    const payload = await apiFetch<TaskPayload>(`/api/study/sessions/${sid}/tasks/${pos}`);
    setTask(payload);
    setItemIdx(0);
    setEvidenceOpen(false);
    setChallenged(false);
    itemStartRef.current = performance.now();
    await apiFetch(`/api/study/sessions/${sid}/events`, {
      method: 'POST',
      body: JSON.stringify({ position: pos, event_type: 'condition_start' }),
    });
  };

  const startSession = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCompleted(false);
    try {
      const info = await apiFetch<StudySessionInfo>('/api/study/sessions', {
        method: 'POST',
        body: JSON.stringify({ participant_id: participantId }),
      });
      setSession(info);
      await loadPosition(info.session_id, 0);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not start study session.');
    }
  };

  const toggleEvidence = async () => {
    const next = !evidenceOpen;
    setEvidenceOpen(next);
    if (next && session && task && current) {
      await apiFetch(`/api/study/sessions/${session.session_id}/events`, {
        method: 'POST',
        body: JSON.stringify({
          position: task.position,
          event_type: 'evidence_expand',
          item_id: current.id,
          evidence_expanded: true,
        }),
      });
    }
  };

  const recordDecision = async (decision: 'accept' | 'edit' | 'reject' | 'flag_error') => {
    if (!session || !task) return;
    const item = task.items[itemIdx];
    const rt = Math.max(0, Math.round(performance.now() - itemStartRef.current));
    setError(null);
    try {
      await apiFetch(`/api/study/sessions/${session.session_id}/events`, {
        method: 'POST',
        body: JSON.stringify({
          position: task.position,
          event_type: 'decision',
          item_id: item.id,
          decision,
          reaction_time_ms: rt,
          evidence_expanded: evidenceOpen,
          challenged,
        }),
      });
      if (itemIdx + 1 < task.items.length) {
        setItemIdx(itemIdx + 1);
        setEvidenceOpen(false);
        setChallenged(false);
        itemStartRef.current = performance.now();
      } else if (task.position + 1 < 3) {
        await loadPosition(session.session_id, task.position + 1);
      } else {
        await apiFetch(`/api/study/sessions/${session.session_id}/events`, {
          method: 'POST',
          body: JSON.stringify({ position: task.position, event_type: 'session_complete' }),
        });
        setCompleted(true);
        setTask(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to log decision.');
    }
  };

  const current = task ? task.items[itemIdx] : null;

  return (
    <section aria-labelledby="study-heading" className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="study-heading" className="text-xl font-semibold text-slate-900">
            Study Mode (Conditions A / B / C)
          </h2>
          <p className="text-sm text-slate-600">
            Counterbalanced within-subjects evaluation on synthetic items (20 suggestions/task, same base model). Pseudonymous IDs only.
          </p>
        </div>
        {canExportCsv && (
          <a
            href="/api/study/export.csv"
            className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-800"
          >
            Download study CSV
          </a>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">
          {error}
        </div>
      )}

      {!session && (
        <form onSubmit={startSession} className="bg-white border border-slate-200 rounded-xl p-6 space-y-4 max-w-lg">
          <div>
            <label htmlFor="study-pid" className="block text-sm font-medium text-slate-700 mb-1">
              Pseudonymous participant ID (e.g. P01)
            </label>
            <input
              id="study-pid"
              value={participantId}
              onChange={(e) => setParticipantId(e.target.value)}
              pattern="[A-Za-z0-9_\-]{2,24}"
              required
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
            />
            <p className="text-xs text-slate-500 mt-1">No names, emails, or phone numbers.</p>
          </div>
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-sm font-medium"
          >
            Start counterbalanced session
          </button>
        </form>
      )}

      {session && completed && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-6 text-sm text-emerald-900 space-y-2">
          <h3 className="font-semibold text-base">Session complete ({session.participant_id})</h3>
          <p>
            All 3 conditions ({session.order_code}) finished and logged pseudonymously. Base model: <code>{session.base_model}</code>.
          </p>
          <button
            type="button"
            onClick={() => {
              setSession(null);
              setCompleted(false);
            }}
            className="mt-2 px-3 py-1.5 rounded-lg bg-teal-700 text-white text-xs font-medium"
          >
            Start new participant session
          </button>
        </div>
      )}

      {session && task && current && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="space-x-2">
              <span className="font-semibold text-slate-900">{task.condition_meta.label}</span>
              <span className="text-slate-500">Order: <code className="font-mono">{session.order_code}</code></span>
              <span className="text-slate-500">Task {task.position + 1}/3 ({task.dataset_id})</span>
            </div>
            <div className="font-mono text-slate-700">
              Item {itemIdx + 1} / {task.items.length}
            </div>
          </div>

          <article className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="px-2 py-0.5 rounded bg-slate-100 font-semibold uppercase text-slate-800">
                Suggested: {current.suggested_theme}
              </span>
              <span className="font-mono text-slate-500">{current.id}</span>
            </div>

            <div className="rounded-lg bg-slate-50 border border-slate-200 p-4 text-sm text-slate-900 leading-relaxed">
              {current.excerpt}
            </div>

            <p className="text-base font-medium text-slate-900">{current.suggested_claim}</p>

            {/* Condition B & C: Provenance panel */}
            {current.provenance && (
              <div className="rounded-lg border border-teal-200 bg-teal-50/40 p-3 space-y-2 text-xs">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <div><span className="text-slate-500">Agent:</span> <code className="font-mono">{current.provenance.agent}</code></div>
                  <div><span className="text-slate-500">Model:</span> <code className="font-mono">{current.provenance.model_version}</code></div>
                  <div><span className="text-slate-500">Prompt:</span> <code className="font-mono">{current.provenance.prompt_version}</code></div>
                  <div><span className="text-slate-500">Privacy:</span> <code className="font-mono">{current.provenance.privacy_status}</code></div>
                </div>
                <button
                  type="button"
                  onClick={toggleEvidence}
                  className="text-teal-800 underline font-medium"
                >
                  {evidenceOpen ? 'Hide evidence span' : 'Inspect evidence span hash'}
                </button>
                {evidenceOpen && (
                  <div className="font-mono text-slate-700 bg-white border border-teal-100 rounded p-2">
                    Span [{current.provenance.source_start}–{current.provenance.source_end}] · SHA-256: {current.provenance.source_span_sha256.slice(0, 20)}…
                  </div>
                )}
              </div>
            )}

            {/* Condition C: Multi-agent cross-check panel */}
            {current.multi_agent && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs space-y-1.5">
                <div className="font-semibold text-amber-900">
                  Multi-agent review chain: {current.multi_agent.agents.join(' → ')}
                </div>
                <p className="text-amber-950">{current.multi_agent.peer_note}</p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-2">
              <button
                type="button"
                onClick={() => recordDecision('accept')}
                className="px-4 py-2 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-medium"
              >
                Accept suggestion
              </button>
              <button
                type="button"
                onClick={() => recordDecision('edit')}
                className="px-4 py-2 rounded-lg border border-teal-700 text-teal-800 hover:bg-teal-50 text-xs font-medium"
              >
                Edit theme
              </button>
              <button
                type="button"
                onClick={() => recordDecision('reject')}
                className="px-4 py-2 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-100 text-xs font-medium"
              >
                Reject / Error
              </button>
              <label className="ml-2 flex items-center gap-1.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={challenged}
                  onChange={(e) => setChallenged(e.target.checked)}
                />
                Flag for challenge
              </label>
            </div>
          </article>
        </div>
      )}
    </section>
  );
};
