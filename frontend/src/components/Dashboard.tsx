import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import type { Summary } from "../types";

const money = (n: number) => "$" + Math.round(n).toLocaleString();

function Kpi({ label, value, sub, warn }: { label: string; value: string | number; sub?: string; warn?: boolean }) {
  return (
    <div className={"card kpi" + (warn ? " warn" : "")}>
      <span className="muted">{label}</span>
      <strong>{value}</strong>
      {sub && <small className="muted">{sub}</small>}
    </div>
  );
}

export default function Dashboard() {
  const [data, setData] = useState<Summary | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.summary().then(setData).catch((e) => setErr(String(e.message ?? e)));
  }, []);

  if (err) return <p className="error">{err}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const k = data.kpis;
  const delta = k.revenue_prev_30d ? ((k.revenue_30d - k.revenue_prev_30d) / k.revenue_prev_30d) * 100 : 0;

  return (
    <div className="stack">
      <div className="grid kpis">
        <Kpi label="Revenue (30d)" value={money(k.revenue_30d)} sub={`${delta >= 0 ? "▲" : "▼"} ${Math.abs(delta).toFixed(1)}% vs prior 30d`} />
        <Kpi label="Orders (30d)" value={k.orders_30d} />
        <Kpi label="Open tickets" value={k.open_tickets} />
        <Kpi label="Low-stock items" value={k.low_stock} warn={k.low_stock > 0} />
        <Kpi label="Pending POs" value={k.pending_pos} />
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Daily revenue</h3>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={data.revenue_by_day}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a3140" />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(d: string) => d.slice(5)} />
              <YAxis tick={{ fontSize: 11 }} tickFormatter={(v: number) => `${Math.round(v / 1000)}k`} />
              <Tooltip formatter={(v) => money(Number(v))} contentStyle={{ background: "#171c26", border: "1px solid #2a3140" }} />
              <Line type="monotone" dataKey="revenue" stroke="#6ea8fe" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="card">
          <h3>Revenue by region</h3>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={data.revenue_by_region}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a3140" />
              <XAxis dataKey="region" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} tickFormatter={(v: number) => `${Math.round(v / 1000)}k`} />
              <Tooltip formatter={(v) => money(Number(v))} contentStyle={{ background: "#171c26", border: "1px solid #2a3140" }} />
              <Bar dataKey="revenue" fill="#7ee0b0" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Top products (30d)</h3>
          <table>
            <tbody>
              {data.top_products.map((p) => (
                <tr key={p.name}>
                  <td>{p.name}</td>
                  <td className="num">{money(p.revenue)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h3>Low stock</h3>
          <table>
            <thead>
              <tr><th>SKU</th><th>Product</th><th className="num">Stock</th><th className="num">Reorder at</th></tr>
            </thead>
            <tbody>
              {data.low_stock_items.map((p) => (
                <tr key={p.sku}>
                  <td>{p.sku}</td><td>{p.name}</td>
                  <td className="num bad">{p.stock}</td><td className="num">{p.reorder_level}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
