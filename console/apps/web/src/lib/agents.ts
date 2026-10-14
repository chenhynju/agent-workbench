export type RunStatus = 'queued' | 'running' | 'awaiting_approval' | 'resume' | 'completed' | 'rejected' | 'failed' | 'cancelled';
export interface Evidence { id: string; title: string; text: string; url?: string; retrieved_at?: string; published_date?: string; source?: string }
export interface AgentReport { title: string; summary: string; claims: { text: string; evidence_ids: string[] }[]; limitations: string[] }
export interface AgentRun { id: string; topic: string; status: RunStatus; created: string; error: string | null; requester: string; mode: string }
export interface AgentDetail extends AgentRun {
  search?: { status: string; credits: number | null; error_code?: string; duration_ms?: number; completed?: number } | null;
  usage?: { charged_tokens: number; estimated_micro_usd: number; cost_known: boolean; uncertain_calls: number };
  model_calls?: { id: string; stage: string; provider: string; model: string; status: string; input_tokens: number | null; output_tokens: number | null; charged_tokens: number; charged_micro_usd: number | null; duration_ms: number | null }[];
  result: AgentReport | null; report_hash: string | null; evidence: Evidence[];
  events: { id: number; stage: string; detail: string; created: string }[];
}
export const STATUS: Record<RunStatus, { label: string; tone: string }> = {
  queued: { label: '排队中', tone: 'slate' }, running: { label: '执行中', tone: 'blue' },
  awaiting_approval: { label: '待人工审批', tone: 'amber' }, resume: { label: '恢复执行', tone: 'blue' },
  completed: { label: '已批准', tone: 'green' }, rejected: { label: '已拒绝', tone: 'red' },
  failed: { label: '执行失败', tone: 'red' }, cancelled: { label: '已取消', tone: 'slate' },
};
export const STAGES: Record<string, string> = { 'tool:web.search': '联网检索', created: '任务已创建', planner: '规划问题与步骤',
  'tool:evidence.search': '检索证据', writer: '撰写报告', reviewer: '评审报告', awaiting_approval: '等待人工审批',
  human_decision: '人工决定', completed: '流程完成', rejected: '报告被拒绝', failed: '执行失败',
  cancelled: '任务取消', retry_requested: '请求重试' };
