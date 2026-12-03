import { useEffect, useState } from "react";
import { api } from "../api";

type Hit = { source: string; content: string; score: number };

export default function Knowledge() {
  const [docs, setDocs] = useState<{ source: string; chunks: number }[]>([]);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = () => api.documents().then(setDocs).catch((e) => setError(String(e.message ?? e)));
  useEffect(() => { refresh(); }, []);

  async function upload(files: FileList | null) {
    if (!files) return;
    setError("");
    setMsg("");
    setBusy(true);
    try {
      for (const f of Array.from(files)) {
        const r = await api.ingest(f.name, await f.text());
        setMsg(`Indexed ${r.source} (${r.chunks} chunks)`);
      }
      await refresh();
    } catch (e) {
      setError(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  async function search() {
    if (!q.trim()) return;
    setError("");
    setBusy(true);
    try {
      setHits(await api.search(q.trim()));
    } catch (e) {
      setError(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid two">
      {error && <p className="error">{error}</p>}
      <div className="card">
        <h3>Knowledge base</h3>
        <p className="muted">Upload .md / .txt files. They are chunked, embedded and stored in pgvector.</p>
        <input type="file" multiple accept=".md,.txt" disabled={busy} onChange={(e) => upload(e.target.files)} />
        {busy && <p className="muted">Working…</p>}
        {msg && <p className="ok-text">{msg}</p>}
        <table>
          <tbody>
            {docs.map((d) => (<tr key={d.source}><td>📄 {d.source}</td><td className="num">{d.chunks} chunks</td></tr>))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>Semantic search</h3>
        <div className="row">
          <input value={q} placeholder="e.g. who approves a $10k purchase?" onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button onClick={search} disabled={busy || !q.trim()}>Search</button>
        </div>
        {!busy && q.trim() && hits.length === 0 && <p className="muted">No matching documents found.</p>}
        {hits.map((h, i) => (
          <div key={i} className="hit">
            <small className="muted">{h.source} · score {h.score}</small>
            <p>{h.content}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
