const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export type ModelName = "openai" | "gemini";

export interface KB {
  id: string;
  name: string;
  description: string;
  persona: string;
  system_prompt: string;
  greeting: string;
  default_model: ModelName;
  created_at: string;
  updated_at: string;
  source_count: number;
  chunk_count: number;
  call_count: number;
}

export type SourceStatus = "pending" | "processing" | "ready" | "failed";

export interface Source {
  id: string;
  kb_id: string;
  kind: "link" | "text" | "doc";
  title: string;
  uri: string;
  crawl_depth: number;
  status: SourceStatus;
  error: string | null;
  chunk_count: number;
  page_count: number;
  created_at: string;
  updated_at: string;
}

export interface SearchHit {
  text: string;
  score: number;
  source_id: string;
  source_title: string;
  source_kind: string;
  url: string | null;
  page: number | null;
  chunk_index: number;
}

export interface Citation {
  n: number;
  title: string;
  url: string | null;
  page: number | null;
  score: number;
  snippet: string;
  source_id: string;
}

export interface TurnMetric {
  id?: string;
  query: string | null;
  ttfa_ms: number | null;
  tool_latency_ms: number | null;
  top_score: number | null;
  ts: number | null;
}

export interface CallLog {
  id: string;
  kb_id: string;
  room_name: string;
  model: string;
  started_at: string;
  ended_at: string | null;
  transcript: { role: "user" | "assistant"; text: string; ts?: number; citations?: Citation[] }[];
  turns: TurnMetric[];
  tool_calls: number;
  avg_ttfa_ms: number | null;
  avg_tool_ms: number | null;
  avg_score: number | null;
}

export interface PublicConfig {
  models: ModelName[];
  embedding_provider: string;
  livekit_configured: boolean;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(BASE + path, {
    ...init,
    headers: isForm ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  config: () => req<PublicConfig>("/api/config"),

  listKBs: () => req<KB[]>("/api/kbs"),
  getKB: (id: string) => req<KB>(`/api/kbs/${id}`),
  createKB: (body: Partial<KB> & { name: string }) => req<KB>("/api/kbs", { method: "POST", body: json(body) }),
  updateKB: (id: string, body: Partial<KB>) => req<KB>(`/api/kbs/${id}`, { method: "PATCH", body: json(body) }),
  deleteKB: (id: string) => req<void>(`/api/kbs/${id}`, { method: "DELETE" }),
  search: (id: string, query: string, top_k = 4) =>
    req<{ results: SearchHit[]; latency_ms: number }>(`/api/kbs/${id}/search`, {
      method: "POST",
      body: json({ query, top_k }),
    }),

  listSources: (kbId: string) => req<Source[]>(`/api/kbs/${kbId}/sources`),
  addLink: (kbId: string, url: string, depth: number) =>
    req<Source>(`/api/kbs/${kbId}/sources/link`, { method: "POST", body: json({ url, depth }) }),
  addText: (kbId: string, title: string, text: string) =>
    req<Source>(`/api/kbs/${kbId}/sources/text`, { method: "POST", body: json({ title, text }) }),
  upload: (kbId: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req<Source[]>(`/api/kbs/${kbId}/sources/upload`, { method: "POST", body: fd });
  },
  reindex: (sourceId: string) => req<Source>(`/api/sources/${sourceId}/reindex`, { method: "POST" }),
  deleteSource: (sourceId: string) => req<void>(`/api/sources/${sourceId}`, { method: "DELETE" }),

  token: (kb_id: string, model: ModelName) =>
    req<{ token: string; url: string; room: string }>("/api/livekit/token", {
      method: "POST",
      body: json({ kb_id, model, participant_name: "Studio user" }),
    }),
  listCalls: (kbId: string) => req<CallLog[]>(`/api/kbs/${kbId}/calls`),
};
