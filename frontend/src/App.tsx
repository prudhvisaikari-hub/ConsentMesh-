import React, { useEffect, useState } from 'react';
import { apiFetch, UserInfo } from './api/client';
import { DashboardPage } from './pages/DashboardPage';
import { ExportsLedgerPage } from './pages/ExportsLedgerPage';
import { LoginPage } from './pages/LoginPage';
import { RecordsPage } from './pages/RecordsPage';
import { ReviewPage } from './pages/ReviewPage';
import { StudyPage } from './pages/StudyPage';

type TabId = 'review' | 'dashboard' | 'records' | 'exports' | 'study';

const TABS: { id: TabId; label: string }[] = [
  { id: 'review', label: 'Review' },
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'records', label: 'Records' },
  { id: 'exports', label: 'Exports & Ledger' },
  { id: 'study', label: 'Study Mode' },
];

export const App: React.FC = () => {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [checking, setChecking] = useState(true);
  const [tab, setTab] = useState<TabId>('review');

  useEffect(() => {
    apiFetch<UserInfo>('/api/auth/me')
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecking(false));
  }, []);

  const logout = async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' });
    setUser(null);
    setTab('review');
  };

  if (checking) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">Loading ConsentMesh…</div>;
  }

  if (!user) {
    return (
      <LoginPage
        onLogin={(u) => {
          setTab('review');
          setUser(u);
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:bg-white focus:px-3 focus:py-1.5 focus:rounded focus:shadow"
      >
        Skip to main content
      </a>

      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-5xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="text-lg font-semibold text-slate-900">ConsentMesh</span>
            <span className="text-xs font-medium bg-teal-50 text-teal-800 border border-teal-200 rounded-full px-2.5 py-0.5">
              Synthetic only
            </span>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="text-slate-600">
              Signed in as <strong className="text-slate-900">{user.username}</strong>{' '}
              (<span className="font-mono">{user.role}</span>)
            </span>
            <button
              type="button"
              onClick={logout}
              className="px-2.5 py-1 rounded-lg border border-slate-300 hover:bg-slate-100 font-medium"
            >
              Sign out
            </button>
          </div>
        </div>
        <nav aria-label="Workspace sections" className="max-w-5xl mx-auto px-4 flex gap-1" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className={`px-4 py-2 text-sm font-medium border-b-2 transition ${
                tab === t.id
                  ? 'border-teal-700 text-teal-800'
                  : 'border-transparent text-slate-600 hover:text-slate-900'
              }`}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>

      <main id="main-content" className="max-w-5xl mx-auto px-4 py-6">
        {tab === 'review' && <ReviewPage user={user} />}
        {tab === 'dashboard' && <DashboardPage />}
        {tab === 'records' && <RecordsPage user={user} />}
        {tab === 'exports' && <ExportsLedgerPage user={user} />}
        {tab === 'study' && <StudyPage user={user} />}
      </main>
    </div>
  );
};
