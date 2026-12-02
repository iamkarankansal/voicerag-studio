import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, type KB, type ModelName } from "../api";
import { ErrorNote } from "./ui";

export default function SettingsPanel({ kb, onSaved }: { kb: KB; onSaved: (kb: KB) => void }) {
  const [form, setForm] = useState({
    name: kb.name,
    description: kb.description,
    persona: kb.persona,
    system_prompt: kb.system_prompt,
    greeting: kb.greeting,
    default_model: kb.default_model,
  });
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const nav = useNavigate();

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setSaved(false);
    setForm({ ...form, [k]: e.target.value });
  };

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      onSaved(await api.updateKB(kb.id, form));
      setSaved(true);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function remove() {
    if (!confirm(`Delete "${kb.name}" with all its sources, vectors and call logs?`)) return;
    try {
      await api.deleteKB(kb.id);
      nav("/");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={save} className="card max-w-3xl space-y-5 p-6">
      <div className="grid gap-5 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="s-name">Name</label>
          <input id="s-name" className="input" value={form.name} onChange={set("name")} />
        </div>
        <div>
          <label className="label" htmlFor="s-model">Default voice model</label>
          <select id="s-model" className="input" value={form.default_model}
            onChange={(e) => setForm({ ...form, default_model: e.target.value as ModelName })}>
            <option value="openai">OpenAI Realtime</option>
            <option value="gemini">Gemini Live</option>
          </select>
        </div>
      </div>
      <div>
        <label className="label" htmlFor="s-desc">Description</label>
        <input id="s-desc" className="input" value={form.description} onChange={set("description")} />
      </div>
      <div>
        <label className="label" htmlFor="s-persona">Persona</label>
        <textarea id="s-persona" className="input min-h-20" value={form.persona} onChange={set("persona")}
          placeholder="Who is the agent? Tone, style, expertise…" />
      </div>
      <div>
        <label className="label" htmlFor="s-prompt">System prompt</label>
        <textarea id="s-prompt" className="input min-h-36 font-mono text-xs" value={form.system_prompt}
          onChange={set("system_prompt")} />
        <p className="mt-1 text-xs text-ink-400">
          Keep the instruction to call <code>search_knowledge_base</code> so answers stay grounded.
        </p>
      </div>
      <div>
        <label className="label" htmlFor="s-greet">Greeting</label>
        <input id="s-greet" className="input" value={form.greeting} onChange={set("greeting")} />
      </div>
      <ErrorNote error={error} />
      <div className="flex items-center justify-between">
        <button type="button" className="btn-danger" onClick={remove}>Delete knowledge base</button>
        <div className="flex items-center gap-3">
          {saved && <span className="text-sm text-emerald-300">Saved</span>}
          <button className="btn-primary">Save changes</button>
        </div>
      </div>
    </form>
  );
}
