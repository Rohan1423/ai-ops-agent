import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { AgentResponse, TraceItem } from "../types";

interface Turn {
  role: "user" | "assistant";
  text: string;
  res?: AgentResponse;
}

const SUGGESTIONS = [
  "Which products are low on stock, and what does our policy say about reordering?",
  "Show revenue by region for the last 30 days",
  "Restock the lowest-stock product according to the reorder playbook",
  "Open urgent tickets? Draft an update email to the customer for the oldest one",
];

function TraceView({ trace }: { trace: TraceItem[] }) {
  if (!trace.length) return null;
  return (
    <details className="trace">
      <summary>🔧 {trace.filter((t) => t.kind === "tool_call").length} tool call(s)</summary>
      {trace.map((t, i) => (
        <div key={i} className={"trace-item " + t.kind + (t.error ? " err" : "")}>
          <b>{t.kind === "tool_call" ? `→ ${t.tool}` : `← ${t.tool}`}</b>
          <pre>{t.kind === "tool_call" ? JSON.stringify(t.args, null, 2) : t.content}</pre>
        </div>
      ))}
    </details>
  );
}

function Approval({ res, onDecide, busy }: { res: AgentResponse; onDecide: (ok: boolean, fb?: string) => void; busy: boolean }) {
  const [fb, setFb] = useState("");
  const actions = res.pending.flatMap((p) => p.actions);
  return (
    <div className="approval">
      <strong>⚠️ Human approval required</strong>
      {actions.map((a) => (
        <div key={a.id} className="action">
          <code>{a.tool}</code>
          <pre>{JSON.stringify(a.args, null, 2)}</pre>
        </div>
      ))}
      <input placeholder="Optional feedback (used if you reject)" value={fb} onChange={(e) => setFb(e.target.value)} />
      <div className="row">
        <button className="ok" disabled={busy} onClick={() => onDecide(true)}>Approve & run</button>
        <button className="no" disabled={busy} onClick={() => onDecide(false, fb)}>Reject</button>
      </div>
    </div>
  );
}

export default function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [threadId, setThreadId] = useState<string | undefined>();
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, busy]);

  const toTurn = (res: AgentResponse): Turn => ({ role: "assistant", text: res.reply ?? "", res });

  async function send(message: string) {
    if (!message.trim() || busy) return;
    setTurns((t) => [...t, { role: "user", text: message }]);
    setInput("");
    setBusy(true);
    try {
      const res = await api.chat(message, threadId);
      setThreadId(res.thread_id);
      setTurns((t) => [...t, toTurn(res)]);
    } catch (e) {
      setTurns((t) => [...t, { role: "assistant", text: `❌ ${(e as Error).message}` }]);
    } finally {
      setBusy(false);
    }
  }

  async function decide(approved: boolean, feedback?: string) {
    if (!threadId) return;
    setBusy(true);
    try {
      const res = await api.approve(threadId, approved, feedback);
      // replace the approval turn with the resumed result
      setTurns((t) => [...t.slice(0, -1), toTurn(res)]);
    } catch (e) {
      setTurns((t) => [...t, { role: "assistant", text: `❌ ${(e as Error).message}` }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      <div className="messages">
        {turns.length === 0 && (
          <div className="empty">
            <p className="muted">Ask about sales, inventory, customers, or company policy — or have me take action.</p>
            <div className="chips">
              {SUGGESTIONS.map((s) => (
                <button key={s} onClick={() => send(s)}>{s}</button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className={"bubble " + t.role}>
            {t.res && <TraceView trace={t.res.trace} />}
            {t.res?.status === "awaiting_approval" && i === turns.length - 1 ? (
              <Approval res={t.res} onDecide={decide} busy={busy} />
            ) : (
              <div className="text">{t.text}</div>
            )}
          </div>
        ))}
        {busy && <div className="bubble assistant muted">Thinking…</div>}
        <div ref={endRef} />
      </div>
      <div className="composer">
        <input
          value={input}
          placeholder="Ask the operations agent…"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send(input)}
          disabled={busy || turns[turns.length - 1]?.res?.status === "awaiting_approval"}
        />
        <button onClick={() => send(input)} disabled={busy}>Send</button>
        <button className="ghost" onClick={() => { setTurns([]); setThreadId(undefined); }}>New chat</button>
      </div>
    </div>
  );
}
