import { useCallback, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useParams } from "react-router-dom";
import { api, type KB } from "../api";
import CallPanel from "../components/CallPanel";
import CallsPanel from "../components/CallsPanel";
import SettingsPanel from "../components/SettingsPanel";
import SourcesPanel from "../components/SourcesPanel";
import { ErrorNote } from "../components/ui";

const TABS = [
  { to: "talk", label: "Talk" },
  { to: "sources", label: "Sources" },
  { to: "calls", label: "Call logs" },
  { to: "settings", label: "Settings" },
];

export default function KBPage() {
  const { id = "" } = useParams();
  const [kb, setKb] = useState<KB | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api.getKB(id).then(setKb).catch((e) => setError(e.message));
  }, [id]);

  useEffect(refresh, [refresh]);

  if (error) return <ErrorNote error={error} />;
  if (!kb) return <p className="text-sm text-ink-400">Loading…</p>;

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">{kb.name}</h1>
          <p className="mt-1 text-sm text-ink-400">
            {kb.source_count} sources · {kb.chunk_count} chunks · {kb.call_count} calls
          </p>
        </div>
      </div>

      <nav className="mt-6 flex gap-1 border-b border-ink-800">
        {TABS.map((t) => (
          <NavLink key={t.to} to={`/kb/${id}/${t.to}`}
            className={({ isActive }) =>
              `-mb-px border-b-2 px-4 py-2.5 text-sm font-medium transition ${
                isActive ? "border-brand text-white" : "border-transparent text-ink-400 hover:text-ink-200"
              }`
            }>
            {t.label}
          </NavLink>
        ))}
      </nav>

      <div className="mt-6">
        <Routes>
          <Route index element={<Navigate to={`/kb/${id}/${kb.chunk_count ? "talk" : "sources"}`} replace />} />
          <Route path="talk" element={<CallPanel kb={kb} onCallEnded={refresh} />} />
          <Route path="sources" element={<SourcesPanel kb={kb} onChange={refresh} />} />
          <Route path="calls" element={<CallsPanel kb={kb} />} />
          <Route path="settings" element={<SettingsPanel kb={kb} onSaved={setKb} />} />
        </Routes>
      </div>
    </div>
  );
}
