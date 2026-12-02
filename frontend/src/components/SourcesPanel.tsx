import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type KB, type SearchHit, type Source } from "../api";
import { ErrorNote, StatusBadge, fmtScore } from "./ui";

type Mode = "link" | "text" | "doc";
const KIND_ICON: Record<Source["kind"], string> = { link: "🔗", text: "📝", doc: "📄" };

export default function SourcesPanel({ kb, onChange }: { kb: KB; onChange: () => void }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState<string | null>(null);
  const prevActive = useRef(0);

  const load = useCallback(() => {
    api.listSources(kb.id).then(setSources).catch((e) => setError(e.message));
  }, [kb.id]);

  useEffect(load, [load]);

  // poll while anything is still indexing; refresh KB counts when a job finishes
  const active = sources.filter((s) => s.status === "pending" || s.status === "processing").length;
  useEffect(() => {
    if (prevActive.current > 0 && active < prevActive.current) onChange();
    prevActive.current = active;
    if (!active) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [active, load, onChange]);

  const wrap = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      load();
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
      <div className="space-y-6">
        <AddSource kbId={kb.id} onAdded={() => wrap(async () => {})} onError={setError} />
        <RetrievalTester kbId={kb.id} />
      </div>

      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-ink-800 px-5 py-3">
          <h2 className="font-medium text-white">Sources</h2>
          <span className="text-xs text-ink-400">
            {sources.length} total{active ? ` · ${active} indexing` : ""}
          </span>
        </div>
        <div className="px-5 pt-3">
          <ErrorNote error={error} />
        </div>
        {sources.length === 0 ? (
          <p className="p-8 text-center text-sm text-ink-400">No sources yet. Add a link, text or document.</p>
        ) : (
          <ul className="divide-y divide-ink-800">
            {sources.map((s) => (
              <li key={s.id} className="flex items-start gap-3 px-5 py-3.5">
                <span className="mt-0.5 text-lg" aria-hidden>{KIND_ICON[s.kind]}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-medium text-ink-200" title={s.title}>{s.title}</span>
                    <StatusBadge status={s.status} />
                  </div>
                  <div className="mt-0.5 truncate text-xs text-ink-400">
                    {s.kind === "link" ? (
                      <a href={s.uri} target="_blank" rel="noreferrer" className="hover:text-ink-200">{s.uri}</a>
                    ) : (
                      s.uri || "pasted text"
                    )}
                    {s.kind === "link" && s.crawl_depth > 0 && ` · crawl depth ${s.crawl_depth}`}
                  </div>
                  {s.status === "ready" && (
                    <div className="mt-1 text-xs text-ink-400">
                      {s.chunk_count} chunks · {s.page_count} {s.kind === "link" ? "pages" : "sections"}
                    </div>
                  )}
                  {s.status === "failed" && s.error && <p className="mt-1 text-xs text-red-300">{s.error}</p>}
                </div>
                <div className="flex shrink-0 gap-1.5">
                  <button className="btn-ghost px-2.5 py-1 text-xs" title="Re-index"
                    disabled={s.status === "processing" || s.status === "pending"}
                    onClick={() => wrap(() => api.reindex(s.id))}>
                    Re-index
                  </button>
                  <button className="btn-danger px-2.5 py-1 text-xs"
                    onClick={() => confirm(`Delete "${s.title}"?`) && wrap(() => api.deleteSource(s.id))}>
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function AddSource({ kbId, onAdded, onError }: { kbId: string; onAdded: () => void; onError: (e: string) => void }) {
  const [mode, setMode] = useState<Mode>("link");
  const [url, setUrl] = useState("");
  const [depth, setDepth] = useState(0);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      if (mode === "link") {
        await api.addLink(kbId, url.trim(), depth);
        setUrl("");
      } else if (mode === "text") {
        await api.addText(kbId, title.trim() || "Pasted text", text);
        setTitle("");
        setText("");
      } else {
        await api.upload(kbId, files);
        setFiles([]);
      }
      onAdded();
    } catch (err) {
      onError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const canSubmit =
    (mode === "link" && /^https?:\/\/.+/.test(url.trim())) ||
    (mode === "text" && text.trim().length > 0) ||
    (mode === "doc" && files.length > 0);

  return (
    <form onSubmit={submit} className="card space-y-4 p-5">
      <h2 className="font-medium text-white">Add a source</h2>
      <div className="grid grid-cols-3 gap-1 rounded-lg bg-ink-950 p-1">
        {(["link", "text", "doc"] as Mode[]).map((m) => (
          <button key={m} type="button" onClick={() => setMode(m)}
            className={`rounded-md py-1.5 text-sm capitalize transition ${
              mode === m ? "bg-ink-700 text-white" : "text-ink-400 hover:text-ink-200"
            }`}>
            {m === "doc" ? "Docs" : m}
          </button>
        ))}
      </div>

      {mode === "link" && (
        <>
          <div>
            <label className="label" htmlFor="src-url">URL</label>
            <input id="src-url" className="input" value={url} onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.com/docs" />
          </div>
          <div>
            <label className="label" htmlFor="src-depth">Crawl same site</label>
            <select id="src-depth" className="input" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
              <option value={0}>Only this page</option>
              <option value={1}>+ 1 level of links</option>
              <option value={2}>+ 2 levels of links</option>
            </select>
          </div>
        </>
      )}

      {mode === "text" && (
        <>
          <div>
            <label className="label" htmlFor="src-title">Title</label>
            <input id="src-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Leave policy" />
          </div>
          <div>
            <label className="label" htmlFor="src-text">Text</label>
            <textarea id="src-text" className="input min-h-40" value={text} onChange={(e) => setText(e.target.value)}
              placeholder="Paste anything here…" />
          </div>
        </>
      )}

      {mode === "doc" && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); setFiles([...files, ...Array.from(e.dataTransfer.files)]); }}
          onClick={() => fileInput.current?.click()}
          className={`cursor-pointer rounded-xl border-2 border-dashed p-6 text-center text-sm transition ${
            drag ? "border-brand bg-brand/10" : "border-ink-700 hover:border-ink-600"
          }`}>
          <input ref={fileInput} type="file" multiple hidden accept=".pdf,.docx,.txt,.md,.markdown"
            onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])])} />
          <p className="text-ink-200">Drop files or click to choose</p>
          <p className="mt-1 text-xs text-ink-400">PDF, DOCX, TXT, MD · up to 25 MB each</p>
          {files.length > 0 && (
            <ul className="mt-3 space-y-1 text-left text-xs text-ink-200">
              {files.map((f, i) => <li key={i} className="truncate">📄 {f.name}</li>)}
            </ul>
          )}
        </div>
      )}

      <button className="btn-primary w-full" disabled={!canSubmit || busy}>
        {busy ? "Adding…" : "Add & index"}
      </button>
    </form>
  );
}

function RetrievalTester({ kbId }: { kbId: string }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [latency, setLatency] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function run(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    try {
      const r = await api.search(kbId, q, 4);
      setHits(r.results);
      setLatency(r.latency_ms);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <form onSubmit={run} className="card space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h2 className="font-medium text-white">Test retrieval</h2>
        {latency != null && <span className="text-xs text-ink-400">{Math.round(latency)} ms</span>}
      </div>
      <div className="flex gap-2">
        <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="What the agent would search…" />
        <button className="btn-ghost" disabled={!q.trim()}>Search</button>
      </div>
      <ErrorNote error={err} />
      {hits?.length === 0 && <p className="text-xs text-ink-400">No matches.</p>}
      <ul className="space-y-2">
        {hits?.map((h, i) => (
          <li key={i} className="rounded-lg bg-ink-950 p-3 text-xs">
            <div className="mb-1 flex justify-between gap-2 text-ink-400">
              <span className="truncate font-medium text-ink-200">
                {h.source_title}{h.page ? ` · p.${h.page}` : ""}
              </span>
              <span className="tabular-nums">{fmtScore(h.score)}</span>
            </div>
            <p className="line-clamp-3 text-ink-400">{h.text}</p>
          </li>
        ))}
      </ul>
    </form>
  );
}
