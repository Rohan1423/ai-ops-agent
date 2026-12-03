import { lazy, Suspense, useState } from "react";
import Chat from "./components/Chat";

const Dashboard = lazy(() => import("./components/Dashboard"));
const Knowledge = lazy(() => import("./components/Knowledge"));
const Operations = lazy(() => import("./components/Operations"));

const TABS = ["Agent", "Dashboard", "Operations", "Knowledge"] as const;
type Tab = (typeof TABS)[number];

export default function App() {
  const [tab, setTab] = useState<Tab>("Agent");
  return (
    <div className="app">
      <header>
        <h1>⚙️ Ops Agent</h1>
        <nav>
          {TABS.map((t) => (
            <button key={t} className={t === tab ? "active" : ""} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {/* Chat stays mounted so the conversation survives tab switches */}
        <div style={{ display: tab === "Agent" ? "block" : "none" }}>
          <Chat />
        </div>
        <Suspense fallback={<p className="muted">Loading view…</p>}>
          {tab === "Dashboard" && <Dashboard />}
          {tab === "Operations" && <Operations />}
          {tab === "Knowledge" && <Knowledge />}
        </Suspense>
      </main>
    </div>
  );
}
