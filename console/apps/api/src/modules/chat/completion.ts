export type HistoryMessage = { role: 'SYSTEM' | 'USER' | 'ASSISTANT'; content: string };

// Conservative budget for the supported text-only protocol; not an exact tokenizer.
export function inputBudget(messages: HistoryMessage[]): number {
  return 32 + messages.reduce((total, m) => total + Buffer.byteLength(m.content, 'utf8') + 16, 0);
}

/** Only completed, successful user/assistant pairs enter the next turn. */
export function completedHistory(messages: Array<HistoryMessage & { error: string | null }>): HistoryMessage[] {
  const result: HistoryMessage[] = [];
  for (let i = 1; i < messages.length; i++) {
    const user = messages[i - 1];
    const assistant = messages[i];
    if (user.role === 'USER' && assistant.role === 'ASSISTANT' && !user.error && !assistant.error) {
      result.push({ role: user.role, content: user.content }, { role: assistant.role, content: assistant.content });
    }
  }
  return result.slice(-20);
}

export interface CompletionResult {
  content: string;
  tokensIn: number | null;
  tokensOut: number | null;
  error: string | null;
  uncertain: boolean;
}

/** Deadline covers response headers AND body; unknown outcomes retain their reservation. */
export async function requestCompletion(
  url: string,
  key: string,
  body: { model: string; max_tokens: number; messages: Array<{ role: string; content: string }> },
  timeoutMs = 60_000,
): Promise<CompletionResult> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const result: CompletionResult = { content: '', tokensIn: null, tokensOut: null, error: null, uncertain: false };
  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` },
      body: JSON.stringify(body), signal: ctrl.signal,
    });
    if (!resp.ok) {
      // Do not expose upstream response bodies (which may contain credentials) to users.
      result.error = `模型供应商返回 HTTP ${resp.status}`;
      // The rejection is definitive even when disposing its body loses transport.
      try { await resp.body?.cancel(); } catch { /* Never expose a disposal error or body. */ }
      return result;
    }
    const data = await resp.json();
    const validToken = (v: unknown): v is number =>
      typeof v === 'number' && Number.isInteger(v) && v >= 0 && v <= 2_147_483_647;
    if (validToken(data?.usage?.prompt_tokens) && validToken(data?.usage?.completion_tokens)) {
      result.tokensIn = data.usage.prompt_tokens;
      result.tokensOut = data.usage.completion_tokens;
    }
    const content = data?.choices?.[0]?.message?.content;
    if (typeof content !== 'string' || !content.length) {
      result.error = '上游返回内容为空或格式不受支持';
      result.uncertain = result.tokensIn === null;
    } else {
      result.content = content;
    }
  } catch {
    result.error = ctrl.signal.aborted ? '模型响应超时（含响应体读取）' : '模型响应读取失败';
    result.uncertain = true;
  } finally {
    clearTimeout(timer);
  }
  return result;
}
