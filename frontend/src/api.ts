import type { AgentResponse, Row, Summary } from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 60_000);
  let res: Response;
  try {
    res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...init,
      signal: controller.signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") {
      throw new Error("Request timed out");
    }
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  summary: () => req<Summary>("/api/dashboard/summary"),
  chat: (message: string, thread_id?: string) =>
    req<AgentResponse>("/api/agent/chat", { method: "POST", body: JSON.stringify({ message, thread_id }) }),
  approve: (thread_id: string, approved: boolean, feedback?: string) =>
    req<AgentResponse>("/api/agent/approve", {
      method: "POST",
      body: JSON.stringify({ thread_id, approved, feedback }),
    }),
  list: (path: "tickets" | "purchase-orders" | "emails" | "audit" | "inventory") => req<Row[]>(`/api/${path}`),
  documents: () => req<{ source: string; chunks: number }[]>("/api/knowledge/documents"),
  ingest: (source: string, text: string) =>
    req<{ source: string; chunks: number }>("/api/knowledge/ingest", {
      method: "POST",
      body: JSON.stringify({ source, text }),
    }),
  search: (q: string) =>
    req<{ source: string; content: string; score: number }[]>(`/api/knowledge/search?q=${encodeURIComponent(q)}`),
};
