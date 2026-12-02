import { useEffect, useState } from "react";
import { api, type CallLog, type KB } from "../api";
import { ErrorNote, Stat, avg, fmtMs, fmtScore } from "./ui";

export default function CallsPanel({ kb }: { kb: KB }) {
  const [calls, setCalls] = useState<CallLog[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listCalls(kb.id).then(setCalls).catch((e) => setError(e.message));
  }, [kb.id]);

  if (error) return <ErrorNote error={error} />;
  if (!calls) return <p className="text-sm text-ink-400">Loading…</p>;
  if (!calls.length)
    return <div className="card p-8 text-center text-sm text-ink-400">No calls yet. Start one from the Talk tab.</div>;

  const allTurns = calls.flatMap((c) => c.turns);
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Calls" value={String(calls.length)} />
        <Stat label="Avg time to first audio" value={fmtMs(avg(allTurns.map((t) => t.ttfa_ms)))} />
        <Stat label="Avg tool latency" value={fmtMs(avg(allTurns.map((t) => t.tool_latency_ms)))} />
        <Stat label="Avg retrieval score" value={fmtScore(avg(allTurns.map((t) => t.top_score)))} />
      </div>

      <div className="card divide-y divide-ink-800">
        {calls.map((c) => (
          <div key={c.id}>
            <button onClick={() => setOpen(open === c.id ? null : c.id)}
              className="flex w-full flex-wrap items-center gap-x-6 gap-y-1 px-5 py-3.5 text-left text-sm hover:bg-ink-800/40">
              <span className="font-medium text-ink-200">{new Date(c.started_at).toLocaleString()}</span>
              <span className="rounded bg-ink-800 px-2 py-0.5 text-xs capitalize">{c.model}</span>
              <span className="text-xs text-ink-400">{duration(c)}</span>
              <span className="text-xs text-ink-400">{c.turns.length} turns · {c.tool_calls} tool calls</span>
              <span className="ml-auto text-xs text-ink-400 tabular-nums">
                TTFA {fmtMs(c.avg_ttfa_ms)} · tool {fmtMs(c.avg_tool_ms)} · score {fmtScore(c.avg_score)}
              </span>
            </button>
            {open === c.id && (
              <div className="space-y-2 bg-ink-950/50 px-5 py-4">
                {c.transcript.length === 0 && <p className="text-xs text-ink-400">No transcript captured.</p>}
                {c.transcript.map((l, i) => (
                  <div key={i} className="text-sm">
                    <span className={l.role === "user" ? "text-sky-300" : "text-brand-soft"}>
                      {l.role === "user" ? "You" : "Agent"}:
                    </span>{" "}
                    <span className="text-ink-200">{l.text}</span>
                    {!!l.citations?.length && (
                      <span className="ml-2 text-xs text-ink-400">
                        [{l.citations.map((x) => x.title + (x.page ? ` p.${x.page}` : "")).join("; ")}]
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function duration(c: CallLog) {
  if (!c.ended_at) return "";
  const s = Math.round((new Date(c.ended_at).getTime() - new Date(c.started_at).getTime()) / 1000);
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}
