import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { Row } from "../types";

const VIEWS = [
  ["tickets", "Tickets"],
  ["purchase-orders", "Purchase orders"],
  ["emails", "Email outbox"],
  ["inventory", "Inventory"],
  ["audit", "Audit log"],
] as const;

export default function Operations() {
  const [view, setView] = useState<(typeof VIEWS)[number][0]>("tickets");
  const [rows, setRows] = useState<Row[]>([]);
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    api.list(view).then(setRows).catch((e) => setErr(String(e.message ?? e)));
  }, [view]);
  useEffect(load, [load]);

  const cols = rows.length ? Object.keys(rows[0]).filter((c) => c !== "body" && c !== "description") : [];
  return (
    <div className="stack">
      <div className="row">
        {VIEWS.map(([k, label]) => (
          <button key={k} className={"pill" + (k === view ? " active" : "")} onClick={() => setView(k)}>
            {label}
          </button>
        ))}
        <button className="ghost" onClick={load}>↻ Refresh</button>
      </div>
      {err && <p className="error">{err}</p>}
      <div className="card scroll">
        <table>
          <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>{cols.map((c) => <td key={c}>{typeof r[c] === "object" ? JSON.stringify(r[c]) : String(r[c] ?? "")}</td>)}</tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="muted">Nothing here yet.</p>}
      </div>
    </div>
  );
}
