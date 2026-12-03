export interface TraceItem {
  kind: "tool_call" | "tool_result";
  tool: string;
  args?: Record<string, unknown>;
  content?: string;
  error?: boolean;
}
export interface PendingAction {
  id: string;
  tool: string;
  args: Record<string, unknown>;
}
export interface ApprovalRequest {
  type: string;
  actions: PendingAction[];
}
export interface AgentResponse {
  thread_id: string;
  status: "completed" | "awaiting_approval";
  reply: string | null;
  trace: TraceItem[];
  pending: ApprovalRequest[];
}
export interface Summary {
  kpis: {
    revenue_30d: number;
    revenue_prev_30d: number;
    orders_30d: number;
    open_tickets: number;
    low_stock: number;
    pending_pos: number;
  };
  revenue_by_day: { date: string; revenue: number }[];
  revenue_by_region: { region: string; revenue: number }[];
  top_products: { name: string; revenue: number }[];
  low_stock_items: { sku: string; name: string; stock: number; reorder_level: number }[];
}
export type Row = Record<string, string | number | null>;
