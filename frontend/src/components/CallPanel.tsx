import {
  BarVisualizer,
  LiveKitRoom,
  RoomAudioRenderer,
  useDataChannel,
  useLocalParticipant,
  useRoomContext,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Citation, type KB, type ModelName, type PublicConfig, type TurnMetric } from "../api";
import { ErrorNote, Stat, avg, fmtMs, fmtScore } from "./ui";

const MODEL_LABEL: Record<ModelName, string> = { openai: "OpenAI Realtime", gemini: "Gemini Live" };

export default function CallPanel({ kb, onCallEnded }: { kb: KB; onCallEnded: () => void }) {
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [model, setModel] = useState<ModelName>(kb.default_model);
  const [conn, setConn] = useState<{ token: string; url: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    api.config().then(setConfig).catch(() => setConfig(null));
  }, []);

  async function start() {
    setBusy(true);
    setError(null);
    setEnded(false);
    try {
      const t = await api.token(kb.id, model);
      setConn({ token: t.token, url: t.url });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (conn) {
    return (
      <LiveKitRoom
        serverUrl={conn.url}
        token={conn.token}
        connect
        audio
        video={false}
        onError={(e) => setError(e.message)}
        onDisconnected={() => {
          setConn(null);
          setEnded(true);
          setTimeout(onCallEnded, 2000); // agent saves the log on shutdown
        }}
      >
        <ActiveCall kb={kb} model={model} />
        <RoomAudioRenderer />
        {error && <div className="mt-4"><ErrorNote error={error} /></div>}
      </LiveKitRoom>
    );
  }

  const noSources = kb.chunk_count === 0;
  return (
    <div className="card mx-auto max-w-xl p-8 text-center">
      <div className="mx-auto flex h-20 w-20 items-center justify-center rounded-full bg-brand/15 text-4xl">🎙️</div>
      <h2 className="mt-5 text-xl font-semibold text-white">Talk to “{kb.name}”</h2>
      <p className="mt-1 text-sm text-ink-400">
        Natural conversation, no push-to-talk. Interrupt any time. Answers come only from your sources.
      </p>

      <div className="mx-auto mt-6 max-w-xs text-left">
        <label className="label" htmlFor="model">Voice model</label>
        <select id="model" className="input" value={model} onChange={(e) => setModel(e.target.value as ModelName)}>
          {(["openai", "gemini"] as ModelName[]).map((m) => (
            <option key={m} value={m}>
              {MODEL_LABEL[m]}
              {config && !config.models.includes(m) ? " (no API key)" : ""}
            </option>
          ))}
        </select>
      </div>

      {noSources && (
        <p className="mt-4 text-sm text-amber-300">This knowledge base has no indexed chunks yet. Add sources first.</p>
      )}
      {config && !config.livekit_configured && (
        <p className="mt-4 text-sm text-amber-300">LiveKit isn't configured on the backend. Set the LIVEKIT_* env vars.</p>
      )}
      {ended && <p className="mt-4 text-sm text-emerald-300">Call ended. It's saved under Call logs.</p>}
      <div className="mt-4"><ErrorNote error={error} /></div>

      <button className="btn-primary mt-6 px-6 py-2.5 text-base" onClick={start} disabled={busy}>
        {busy ? "Connecting…" : "Start talking"}
      </button>
    </div>
  );
}

interface CitationEvent {
  query: string;
  latency_ms: number;
  citations: Citation[];
}

const decode = (p: Uint8Array) => {
  try {
    return JSON.parse(new TextDecoder().decode(p));
  } catch {
    return null;
  }
};

function ActiveCall({ kb, model }: { kb: KB; model: ModelName }) {
  const room = useRoomContext();
  const { state, audioTrack } = useVoiceAssistant();
  const { isMicrophoneEnabled, localParticipant } = useLocalParticipant();
  const transcriptions = useTranscriptions();

  const [turns, setTurns] = useState<TurnMetric[]>([]);
  const [lastSearch, setLastSearch] = useState<CitationEvent | null>(null);
  const [citationsByMsg, setCitationsByMsg] = useState<Record<string, Citation[]>>({});
  const pending = useRef<Citation[] | null>(null);
  const seen = useRef(new Set<string>());
  const [slowAgent, setSlowAgent] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);

  useDataChannel("citations", (msg) => {
    const data = decode(msg.payload) as CitationEvent | null;
    if (!data) return;
    pending.current = data.citations;
    setLastSearch(data);
  });

  useDataChannel("metrics", (msg) => {
    const data = decode(msg.payload);
    if (data?.type === "turn") setTurns((t) => [...t, data as TurnMetric]);
  });

  const localId = localParticipant.identity;

  // attach the most recent search results to the next agent message that starts
  useEffect(() => {
    for (const t of transcriptions) {
      const id = t.streamInfo.id;
      if (seen.current.has(id)) continue;
      seen.current.add(id);
      if (t.participantInfo.identity !== localId && pending.current?.length) {
        const cites = pending.current;
        pending.current = null;
        setCitationsByMsg((prev) => ({ ...prev, [id]: cites }));
      }
    }
  }, [transcriptions, localId]);

  const lines = useMemo(
    () =>
      [...transcriptions]
        .sort((a, b) => a.streamInfo.timestamp - b.streamInfo.timestamp)
        .map((t) => ({
          id: t.streamInfo.id,
          isUser: t.participantInfo.identity === localId,
          text: t.text,
        })),
    [transcriptions, localId],
  );

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [lines, citationsByMsg]);

  // bring the whole call card into view when the call starts
  useEffect(() => {
    document.getElementById("call-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const agentReady = !["disconnected", "connecting", "initializing"].includes(state);
  useEffect(() => {
    if (agentReady) return setSlowAgent(false);
    const t = setTimeout(() => setSlowAgent(true), 15000);
    return () => clearTimeout(t);
  }, [agentReady]);

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      {/* left: visualizer + transcript */}
      <div id="call-card" className="card flex h-[calc(100vh-7rem)] min-h-[460px] scroll-mt-20 flex-col overflow-hidden">
        <div className="flex items-center justify-between border-b border-ink-800 px-5 py-3">
          <div className="flex items-center gap-2 text-sm">
            <span className={`h-2 w-2 rounded-full ${agentReady ? "bg-emerald-400" : "animate-pulse bg-amber-400"}`} />
            <span className="text-ink-200">{MODEL_LABEL[model]}</span>
            <span className="text-ink-400">· {agentReady ? state : "waiting for agent…"}</span>
          </div>
          <div className="flex gap-2">
            <button className="btn-ghost px-3 py-1.5 text-xs"
              onClick={() => localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}>
              {isMicrophoneEnabled ? "Mute mic" : "Unmute mic"}
            </button>
            <button className="btn-danger px-3 py-1.5 text-xs" onClick={() => room.disconnect()}>
              End call
            </button>
          </div>
        </div>

        <div className="h-36 shrink-0 border-b border-ink-800 bg-ink-950/60 px-8 py-6">
          <BarVisualizer state={state} trackRef={audioTrack} barCount={7} options={{ minHeight: 16 }} />
        </div>

        <div ref={scroller} className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {slowAgent && (
            <ErrorNote error="The agent hasn't joined yet. Is the Python agent worker running and connected to the same LiveKit project?" />
          )}
          {lines.length === 0 && agentReady && (
            <p className="pt-8 text-center text-sm text-ink-400">Say hi! Ask something about “{kb.name}”.</p>
          )}
          {lines.map((l) => (
            <div key={l.id} className={`flex ${l.isUser ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
                l.isUser ? "rounded-br-sm bg-brand text-white" : "rounded-bl-sm bg-ink-800 text-ink-200"
              }`}>
                {l.text}
                {!!citationsByMsg[l.id]?.length && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {citationsByMsg[l.id].map((c) => <CitationChip key={c.n} c={c} />)}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* right: metrics + sources */}
      <div className="space-y-6">
        <div className="card p-5">
          <h3 className="mb-3 text-sm font-medium text-white">Live metrics</h3>
          <div className="grid grid-cols-2 gap-2">
            <Stat label="Time to first audio" value={fmtMs(turns.at(-1)?.ttfa_ms)} hint={`avg ${fmtMs(avg(turns.map((t) => t.ttfa_ms)))}`} />
            <Stat label="Tool latency" value={fmtMs(turns.at(-1)?.tool_latency_ms ?? lastSearch?.latency_ms)}
              hint={`avg ${fmtMs(avg(turns.map((t) => t.tool_latency_ms)))}`} />
            <Stat label="Top retrieval score" value={fmtScore(turns.at(-1)?.top_score ?? lastSearch?.citations[0]?.score)}
              hint={`avg ${fmtScore(avg(turns.map((t) => t.top_score)))}`} />
            <Stat label="Turns" value={String(turns.length)} hint={`${turns.filter((t) => t.tool_latency_ms != null).length} with tool calls`} />
          </div>
          {turns.length > 0 && (
            <table className="mt-4 w-full text-xs tabular-nums">
              <thead className="text-ink-400">
                <tr><th className="text-left font-medium">#</th><th className="text-right font-medium">TTFA</th>
                  <th className="text-right font-medium">Tool</th><th className="text-right font-medium">Score</th></tr>
              </thead>
              <tbody>
                {turns.slice(-8).map((t, i) => (
                  <tr key={t.id ?? i} className="border-t border-ink-800" title={t.query ?? ""}>
                    <td className="py-1 text-ink-400">{turns.length - Math.min(turns.length, 8) + i + 1}</td>
                    <td className="text-right">{fmtMs(t.ttfa_ms)}</td>
                    <td className="text-right">{fmtMs(t.tool_latency_ms)}</td>
                    <td className="text-right">{fmtScore(t.top_score)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card p-5">
          <h3 className="text-sm font-medium text-white">Sources used</h3>
          {!lastSearch ? (
            <p className="mt-2 text-xs text-ink-400">Chunks the agent retrieves will show up here.</p>
          ) : (
            <>
              <p className="mt-1 text-xs text-ink-400">Searched: “{lastSearch.query}”</p>
              {lastSearch.citations.length === 0 && (
                <p className="mt-3 text-xs text-amber-300">Nothing relevant found, so the agent should say it's not in the sources.</p>
              )}
              <ul className="mt-3 space-y-2">
                {lastSearch.citations.map((c) => (
                  <li key={c.n} className="rounded-lg bg-ink-950 p-3 text-xs">
                    <div className="mb-1 flex justify-between gap-2">
                      <span className="truncate font-medium text-ink-200">
                        [{c.n}] {c.url ? <a href={c.url} target="_blank" rel="noreferrer" className="hover:underline">{c.title}</a> : c.title}
                        {c.page ? ` · p.${c.page}` : ""}
                      </span>
                      <span className="text-ink-400 tabular-nums">{fmtScore(c.score)}</span>
                    </div>
                    <p className="line-clamp-4 text-ink-400">{c.snippet}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function CitationChip({ c }: { c: Citation }) {
  const label = `${c.n}. ${c.title}${c.page ? ` p.${c.page}` : ""}`;
  const cls = "inline-block max-w-56 truncate rounded-full bg-ink-950/70 px-2 py-0.5 text-[11px] text-ink-400";
  return c.url ? (
    <a href={c.url} target="_blank" rel="noreferrer" title={c.snippet} className={`${cls} hover:text-ink-200`}>{label}</a>
  ) : (
    <span title={c.snippet} className={cls}>{label}</span>
  );
}
