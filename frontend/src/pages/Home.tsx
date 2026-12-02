import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type KB } from "../api";
import { ErrorNote } from "../components/ui";

const EXAMPLES = ["JEE Physics Notes", "Company HR Policy", "Product Docs"];

export default function Home() {
  const [kbs, setKbs] = useState<KB[] | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();

  useEffect(() => {
    api.listKBs().then(setKbs).catch((e) => setError(String(e.message ?? e)));
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const kb = await api.createKB({ name: name.trim(), description });
      nav(`/kb/${kb.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_360px]">
      <section>
        <h1 className="text-2xl font-semibold text-white">Knowledge bases</h1>
        <p className="mt-1 text-sm text-ink-400">
          Each one has its own sources, persona and system prompt. Open one to add sources and talk to it.
        </p>

        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          {kbs === null && !error && <p className="text-sm text-ink-400">Loading…</p>}
          {kbs?.length === 0 && (
            <div className="card col-span-full p-8 text-center text-sm text-ink-400">
              No knowledge bases yet. Create your first one on the right.
            </div>
          )}
          {kbs?.map((kb) => (
            <Link key={kb.id} to={`/kb/${kb.id}`} className="card group p-5 transition hover:border-brand/60">
              <div className="flex items-start justify-between gap-3">
                <h2 className="font-medium text-white group-hover:text-brand-soft">{kb.name}</h2>
                <span className="rounded-md bg-ink-800 px-2 py-0.5 text-[11px] text-ink-400 capitalize">
                  {kb.default_model}
                </span>
              </div>
              {kb.description && <p className="mt-1 line-clamp-2 text-sm text-ink-400">{kb.description}</p>}
              <div className="mt-4 flex gap-4 text-xs text-ink-400">
                <span>{kb.source_count} sources</span>
                <span>{kb.chunk_count} chunks</span>
                <span>{kb.call_count} calls</span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <aside>
        <form onSubmit={create} className="card space-y-4 p-5">
          <h2 className="font-medium text-white">New knowledge base</h2>
          <div>
            <label className="label" htmlFor="kb-name">Name</label>
            <input id="kb-name" className="input" value={name} onChange={(e) => setName(e.target.value)}
              placeholder="e.g. JEE Physics Notes" />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {EXAMPLES.map((ex) => (
                <button type="button" key={ex} onClick={() => setName(ex)}
                  className="rounded-full border border-ink-700 px-2.5 py-0.5 text-xs text-ink-400 hover:text-ink-200">
                  {ex}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="label" htmlFor="kb-desc">Description</label>
            <textarea id="kb-desc" className="input min-h-20" value={description}
              onChange={(e) => setDescription(e.target.value)} placeholder="What's inside? (optional)" />
          </div>
          <ErrorNote error={error} />
          <button className="btn-primary w-full" disabled={busy || !name.trim()}>
            {busy ? "Creating…" : "Create"}
          </button>
        </form>
      </aside>
    </div>
  );
}
