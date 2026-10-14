'use client';
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useFieldArray, useForm } from 'react-hook-form';
import { Activity, ArrowRight, Check, Download, FileText, Loader2, Plus, RefreshCw, ShieldCheck, Workflow, X } from 'lucide-react';
import { api } from '@/lib/api';
import { AgentDetail, AgentRun, Evidence, RunStatus, STAGES, STATUS } from '@/lib/agents';
import { useAuthStore } from '@/store/auth';
import { Badge, Button, Card, Input, Textarea } from '@/components/ui';

type Runtime = { worker: string; mode: string; storage?: string; search_configured?: boolean; providers?: { name: string; model?: string; configured: boolean; pricing_configured: boolean }[] };
type Form = { web_search: boolean; provider: string; topic: string; evidence: Omit<Evidence, 'id'>[] };
function message(error: unknown): string {
  const e = error as { response?: { data?: { message?: string | string[] } }; message?: string };
  const value = e.response?.data?.message ?? e.message ?? '请求失败，请重试';
  return Array.isArray(value) ? value.join('；') : value;
}

export default function AgentsPage() {
  const org = useAuthStore(s => s.currentOrgId);
  const user = useAuthStore(s => s.user);
  const hasPerm = useAuthStore(s => s.hasPerm);
  const perms = useAuthStore(s => s.perms);
  const roleKeys = useAuthStore(s => s.roleKeys);
  const permissionVersion = perms.join(',') + roleKeys.join(',');
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [rawDetail, setDetail] = useState<AgentDetail | null>(null);
  const [dataOrg, setDataOrg] = useState<string | null>(null);
  const detail = dataOrg === org ? rawDetail : null;
  const [filter, setFilter] = useState<'all' | RunStatus>('all');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [runtime, setRuntime] = useState<Runtime | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const scope = useRef(org);
  scope.current = org;
  const requestKey = useRef({ body: '', key: '' });
  const { register, control, handleSubmit, reset, setValue, formState: { errors } } = useForm<Form>({
    defaultValues: { web_search: false, provider: '', topic: '', evidence: [{ title: '', text: '', url: '' }] },
  });
  const { fields, append, remove } = useFieldArray({ control, name: 'evidence' });

  useEffect(() => {
    setSelected(null); setDetail(null); setRuns([]); setError(''); setLoading(true); setBusy(false);
    setShowCreate(false); setRuntime(null); reset(); requestKey.current = { body: '', key: '' };
  }, [org, reset]);

  useEffect(() => {
    if (!org || !hasPerm('agent:read')) { setLoading(false); return; }
    let active = true;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (!active) return;
      try {
        if (!document.hidden) {
          const [list, current, health] = await Promise.all([
            api.get<AgentRun[]>('/agents/runs', { signal: controller.signal }),
            selected ? api.get<AgentDetail>(`/agents/runs/${selected}`, { signal: controller.signal }) : Promise.resolve(null),
            api.get<Runtime>('/agents/status', { signal: controller.signal }),
          ]);
          if (active && scope.current === org) { setRuns(list.data); setDetail(current?.data ?? null); setRuntime(health.data); setDataOrg(org); setError(''); }
        }
      } catch (e) {
        if (active && scope.current === org) setError(message(e));
      } finally {
        if (active) { setLoading(false); timer = setTimeout(poll, 3000); }
      }
    }
    void poll();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [org, selected, refresh, hasPerm, permissionVersion]);

  const create = handleSubmit(async value => {
    const capturedOrg = org;
    if (value.evidence.some(e => Boolean(e.title.trim()) !== Boolean(e.text.trim()))) { setError('每条证据需要同时填写标题和正文。'); return; }
    if (!value.web_search && !value.evidence.some(e => e.title.trim() && e.text.trim())) { setError('请添加至少一条证据，或启用联网检索。'); return; }
    const payload = { web_search: value.web_search, provider: value.provider || undefined, topic: value.topic.trim(), evidence: value.evidence.filter(e => e.title.trim() && e.text.trim()).map((e, i) => ({ ...e, id: `E${i + 1}` })) };
    const body = JSON.stringify(payload);
    if (requestKey.current.body !== body) requestKey.current = { body, key: crypto.randomUUID() };
    setBusy(true); setError('');
    try {
      const { data } = await api.post<{ id: string }>('/agents/runs', payload, { headers: { 'Idempotency-Key': requestKey.current.key } });
      if (scope.current !== capturedOrg) return;
      setSelected(data.id); setShowCreate(false); reset(); requestKey.current = { body: '', key: '' }; setRefresh(v => v + 1);
    } catch (e) { if (scope.current === capturedOrg) setError(message(e)); }
    finally { if (scope.current === capturedOrg) setBusy(false); }
  });

  async function action(kind: 'decision' | 'cancel' | 'retry', approved?: boolean) {
    if (!detail || busy) return;
    const capturedOrg = org;
    setBusy(true); setError('');
    try {
      await api.post(`/agents/runs/${detail.id}/${kind}`, kind === 'decision' ? { approved, report_hash: detail.report_hash } : undefined);
      if (scope.current === capturedOrg) { setDetail(null); setRefresh(v => v + 1); }
    } catch (e) { if (scope.current === capturedOrg) setError(message(e)); }
    finally { if (scope.current === capturedOrg) setBusy(false); }
  }

  function download() {
    if (detail?.status !== 'completed' || !detail.result) return;
    const blob = new Blob([JSON.stringify({ run_id: detail.id, report_hash: detail.report_hash,
      report: detail.result, evidence: detail.evidence, usage: detail.usage, model_calls: detail.model_calls, search: detail.search }, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url; link.download = `report-${detail.id}.json`; link.click();
    URL.revokeObjectURL(url);
  }

  if (!hasPerm('agent:read')) return <div className="p-8 text-slate-500">你没有当前组织的 Agent 工作流访问权限。</div>;
  const currentRuns = dataOrg === org ? runs : [];
  const visible = currentRuns.filter(r => filter === 'all' || r.status === filter);
  const awaiting = currentRuns.filter(r => r.status === 'awaiting_approval').length;
  const running = currentRuns.filter(r => ['running', 'queued', 'resume'].includes(r.status)).length;
  const completed = currentRuns.filter(r => r.status === 'completed').length;
  const reviewerAllowed = hasPerm('agent:approve') && detail?.requester !== user?.id;

  return <div className="mx-auto max-w-[1600px] p-6 lg:p-8">
    <div className="mb-7 flex flex-wrap items-start justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-sm font-medium text-emerald-700"><Workflow size={16} /> Agent Workbench</div>
        <h1 className="text-2xl font-bold text-slate-900">调研与审批工作流</h1><p className="mt-2 text-sm text-slate-500">提交问题和资料，获得带引用的调研报告，再交给同事核对批准。适用于方案比较、资料整理和风险分析。</p></div>
      <div className="flex gap-2">{hasPerm('agent:observe') && <Link href="/agents/operations" className="rounded-lg border px-3 py-2 text-sm text-emerald-700">告警与日志</Link>}<Button variant="secondary" onClick={() => setRefresh(v => v + 1)}><RefreshCw size={15} />刷新</Button>
        {hasPerm('agent:create') && <Button onClick={() => setShowCreate(v => !v)}><Plus size={16} />新建调研</Button>}</div>
    </div>
    <Card className="mb-6 p-5"><h2 className="font-semibold">第一次使用？按这四步完成一份报告</h2><ol className="mt-3 grid gap-3 text-sm text-slate-600 sm:grid-cols-4"><li>1. 新建调研，说明需要解决的问题</li><li>2. 粘贴资料正文，或启用联网检索</li><li>3. 查看报告、引用和执行进度</li><li>4. 另一位审批者核对后批准，导出 JSON</li></ol><p className="mt-3 text-xs text-slate-500">系统依次规划、检索证据、撰写和评审。人工审批由同一组织的另一位有审批权限的成员完成；创建者不能自审批。</p>{!hasPerm('agent:create') && <p className="mt-3 text-sm text-amber-700">你可以查看任务。需要发起调研时，请联系组织管理员开通创建权限。</p>}</Card>
    <div className="mb-6 grid gap-4 sm:grid-cols-3">{[
      ['进行中的任务', running, Activity], ['等待人工审批', awaiting, ShieldCheck], ['已批准的报告', completed, FileText],
    ].map(([label, count, Icon]) => { const Symbol = Icon as typeof Activity; return <Card key={String(label)} className="flex items-center justify-between p-5">
      <div><p className="text-sm text-slate-500">{String(label)}</p><p className="mt-2 text-3xl font-semibold text-slate-900">{String(count)}</p></div><Symbol className="text-emerald-600" size={24} /></Card>; })}</div>
    {error && <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">{error}</div>}
    {runtime && <p className={`mb-5 text-sm ${runtime.worker === 'up' ? 'text-slate-500' : 'text-amber-700'}`}>
      {runtime.mode === 'demo' ? '演示模式' : '真实模型模式'} · {runtime.worker === 'up' ? '执行服务在线' : '执行服务离线，已提交任务将等待恢复'} · {runtime.storage === 'postgresql' ? '持久化与并发执行已启用' : '本地开发存储'} · 统计范围为最近 100 条可见任务</p>}
    {showCreate && <Card className="mb-6 p-6"><form onSubmit={create}><div className="flex items-center justify-between"><h2 className="text-lg font-semibold">新建证据调研</h2><Button type="button" variant="ghost" aria-label="关闭新建表单" onClick={() => setShowCreate(false)}><X size={18} /></Button></div>
      <label className="mb-2 mt-5 block text-sm font-medium" htmlFor="provider">模型方案</label><p className="mb-2 text-xs text-slate-500">不确定如何选择时，保留团队默认方案。真实模型调用会计入团队预算。</p>
      <select id="provider" {...register('provider')} className="w-full rounded-lg border px-3 py-2"><option value="">使用团队默认方案（支持按角色配置模型）</option>{runtime?.providers?.map(p => <option key={p.name} value={p.name} disabled={!p.configured}>{p.name} {p.model ?? ''} {p.configured ? '' : '（未配置）'}</option>)}</select>
      <label className="mb-2 mt-5 block text-sm font-medium" htmlFor="topic">调研问题</label><Input id="topic" placeholder="例如：比较两种 Agent 重试方案的可靠性" {...register('topic', { required: '请输入问题', minLength: 3, maxLength: 500 })} />
      {errors.topic && <p className="mt-1 text-xs text-red-600">调研问题需为 3–500 字符。</p>}
      <p className="mt-2 text-xs text-slate-500">写清比较对象、关注维度和期望结果；系统只会依据可用证据给出结论。</p><div className="mt-3 flex flex-wrap gap-2">{['比较方案 A 和方案 B 的成本、风险与适用条件，给出建议并标注资料缺口。', '整理以下项目资料，归纳当前进展、主要风险和需要确认的问题。', '分析以下客户反馈，归纳常见问题、影响和改进优先级，并引用原始反馈。'].map((topic, i) => <Button key={topic} type="button" variant="secondary" size="sm" onClick={() => setValue('topic', topic, { shouldValidate: true })}>{['方案比较', '项目复盘', '客户反馈'][i]}示例</Button>)}</div>
      <label className="mt-4 flex gap-2 text-sm"><input type="checkbox" {...register('web_search')} disabled={!runtime?.search_configured || runtime.mode !== 'live'} />联网检索（将调研问题发送给搜索服务）</label>
      <p className="mt-2 text-xs text-slate-500">{runtime?.search_configured ? '可使用提供的资料，也可补充最多 5 个联网来源。' : '搜索服务尚未配置，当前使用你提供的资料。'}</p>
      <p className="mt-4 text-sm text-slate-600">资料输入：每条证据同时填写标题和正文。来源地址用于标注出处，仅填网址不会自动读取页面；不联网时至少提供一条资料。请确认资料允许发送给团队配置的模型服务。</p>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">{fields.map((field, i) => <div key={field.id} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
        <div className="mb-3 flex items-center justify-between"><span className="text-sm font-semibold">证据 E{i + 1}</span>{fields.length > 1 && <Button type="button" size="sm" variant="ghost" onClick={() => remove(i)}>移除</Button>}</div>
        <label className="mb-1 block text-xs" htmlFor={`title-${i}`}>标题</label><Input id={`title-${i}`} {...register(`evidence.${i}.title`, { maxLength: 200 })} />
        <label className="mb-1 mt-3 block text-xs" htmlFor={`url-${i}`}>来源地址（可选）</label><Input id={`url-${i}`} {...register(`evidence.${i}.url`, { maxLength: 1000 })} />
        <label className="mb-1 mt-3 block text-xs" htmlFor={`text-${i}`}>证据正文</label><Textarea id={`text-${i}`} rows={5} placeholder="粘贴相关段落、项目说明或客户反馈。每条最多 12,000 字符。" {...register(`evidence.${i}.text`, { maxLength: 12000 })} />
        {errors.evidence?.[i] && <p className="mt-1 text-xs text-red-600">请填写标题和正文，并检查长度。</p>}
      </div>)}</div><div className="mt-4 flex justify-between"><Button type="button" variant="secondary" disabled={fields.length >= 12} onClick={() => append({ title: '', text: '', url: '' })}><Plus size={14} />添加证据（最多 12 条）</Button>
        <Button type="submit" disabled={busy || !runtime}>{busy && <Loader2 size={15} className="animate-spin" />}{busy ? '正在提交…' : '开始调研'}<ArrowRight size={15} /></Button></div>
    </form></Card>}
    <div className="grid items-start gap-6 xl:grid-cols-[380px_1fr]">
      <Card className="overflow-hidden"><div className="border-b border-slate-100 p-4"><div className="flex items-center justify-between"><h2 className="font-semibold">任务列表</h2><span className="text-xs text-slate-400">最近 100 条 · 自动刷新</span></div>
        <label htmlFor="filter" className="sr-only">筛选任务状态</label><select id="filter" className="mt-3 w-full rounded-lg border border-slate-200 p-2 text-sm" value={filter} onChange={e => setFilter(e.target.value as 'all' | RunStatus)}><option value="all">全部状态</option>{Object.entries(STATUS).map(([key, v]) => <option value={key} key={key}>{v.label}</option>)}</select></div>
        {loading ? <p className="p-6 text-sm text-slate-400">加载任务…</p> : !visible.length ? <div className="p-8 text-center"><Workflow className="mx-auto mb-3 text-slate-300" /><p className="text-sm text-slate-500">暂无符合条件的任务</p></div> : visible.map(r => <button key={r.id} onClick={() => { setSelected(r.id); setDetail(null); }} className={`block w-full border-b border-slate-100 p-4 text-left transition hover:bg-slate-50 ${selected === r.id ? 'bg-emerald-50 ring-1 ring-inset ring-emerald-200' : ''}`}>
          <div className="mb-2 flex justify-between gap-3"><Badge tone={STATUS[r.status]?.tone}>{STATUS[r.status]?.label ?? r.status}</Badge><span className="text-xs text-slate-400">{r.mode === 'demo' ? '演示' : '真实模型'}</span></div><p className="line-clamp-2 text-sm font-medium text-slate-800">{r.topic}</p><p className="mt-2 text-xs text-slate-400">{r.created} UTC · {r.id.slice(0, 8)}</p></button>)}
      </Card>
      {!detail ? <Card className="flex min-h-[420px] flex-col items-center justify-center p-10 text-center"><FileText size={40} className="mb-4 text-slate-300" /><h2 className="font-semibold text-slate-700">{selected ? '正在读取任务…' : '选择一个任务'}</h2><p className="mt-2 max-w-md text-sm text-slate-500">查看执行过程、原始证据与报告。报告生成后，由另一位有审批权限的成员核对。</p></Card> : <div className="space-y-5">
        <Card className="p-6"><div className="flex flex-wrap items-start justify-between gap-3"><div><Badge tone={STATUS[detail.status].tone}>{STATUS[detail.status].label}</Badge><h2 className="mt-3 text-lg font-semibold">{detail.result?.title ?? runs.find(r => r.id === selected)?.topic}</h2><p className="mt-2 text-xs text-slate-400 break-all">{detail.id}</p></div>{detail.status === 'completed' && <Button variant="secondary" onClick={download}><Download size={15} />导出报告（JSON）</Button>}</div>
          <p role="status" className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">{({queued: '任务已提交，等待执行服务领取。页面会自动刷新，无需重复提交。', running: '正在调研。下方时间线展示各角色的执行进度，报告生成后会进入人工审批。', resume: '正在恢复执行，请查看时间线中的最新进度。', awaiting_approval: '报告已生成，等待另一位审批者核对结论和引用。', completed: '报告已获批准，可查看引用并导出报告、证据和用量记录。', rejected: '审批者已拒绝这份报告。请核对资料和问题，再发起新的调研。', failed: '执行未完成。请查看下方错误；有管理权限的成员可在排查后重新执行。', cancelled: '任务已取消。如需继续，请新建调研。'} as Record<RunStatus, string>)[detail.status]}</p>
          {detail.mode === 'demo' && <p className="mt-4 rounded-lg bg-blue-50 p-3 text-sm text-blue-700">演示运行：使用确定性流程，未调用真实模型或互联网检索。</p>}
          {detail.error && <p className="mt-4 text-sm text-red-600">执行失败：{({provider_authentication:'模型认证失败',provider_configuration:'模型配置有误',provider_transient:'模型服务暂时不可用',budget_exceeded:'预算不足或任务执行权已改变',provider_response:'模型返回了不完整或无效结果',search_unavailable:'联网检索失败，请查看搜索状态或告警日志，未知结果不可自动重发'} as Record<string,string>)[detail.error] ?? detail.error}。检查配置或预算后再重试。</p>}
          {detail.result && <div className="mt-5 space-y-5"><p className="whitespace-pre-wrap text-sm leading-7 text-slate-600">{detail.result.summary}</p><div><h3 className="mb-3 text-sm font-semibold">结论与引用</h3>{detail.result.claims.map((claim, i) => <div key={i} className="mb-3 rounded-lg border border-slate-100 p-4"><p className="whitespace-pre-wrap text-sm leading-7 text-slate-800">{claim.text}</p><div className="mt-2 flex gap-2">{claim.evidence_ids.map(id => <a key={id} href={`#evidence-${id}`} className="text-xs font-medium text-emerald-700">[{id}]</a>)}</div></div>)}</div><div className="rounded-lg bg-amber-50 p-4"><h3 className="text-sm font-semibold text-amber-900">报告局限</h3><ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-800">{detail.result.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></div></div>}
          {detail.status === 'awaiting_approval' && <div className="mt-5 border-t border-slate-100 pt-5"><p className="mb-3 text-sm text-slate-500">逐项核对引用是否支持结论。创建者不能审批自己的报告。</p>{reviewerAllowed ? <div className="flex gap-2"><Button variant="success" disabled={busy} onClick={() => action('decision', true)}><Check size={15} />批准报告</Button><Button variant="danger" disabled={busy} onClick={() => action('decision', false)}><X size={15} />拒绝报告</Button></div> : <p className="text-sm text-amber-700">等待其他审批者处理。</p>}</div>}
          {hasPerm('agent:manage') && <div className="mt-4 flex gap-2">{detail.status === 'failed' && <Button variant="secondary" disabled={busy} onClick={() => action('retry')}>重新执行</Button>}{['queued', 'awaiting_approval', 'failed'].includes(detail.status) && <Button variant="ghost" disabled={busy} onClick={() => action('cancel')}>取消任务</Button>}</div>}
        </Card>
        {detail.search && <Card className="p-6"><h3 className="font-semibold">联网搜索记录</h3><p className="mt-2 text-sm">{({completed:'检索完成',failed:'检索失败',uncertain:'结果待核对',started:'调用中'} as Record<string,string>)[detail.search.status] || detail.search.status} · {detail.search.credits == null ? '费用额度待确认' : `${detail.search.credits} 个搜索额度`} · {detail.search.duration_ms ?? '—'} ms</p>{detail.search.error_code && <p className="mt-2 text-sm text-amber-700">错误代码：{detail.search.error_code}。请核对后处理，不会自动重复收费调用。</p>}</Card>}
        {detail.model_calls && detail.model_calls.length > 0 && <Card className="p-6"><h3 className="font-semibold">模型调用与费用</h3><p className="mt-2 text-sm text-slate-500">计入预算 {detail.usage?.charged_tokens.toLocaleString()} tokens · {detail.usage?.cost_known ? `估算 $${((detail.usage?.estimated_micro_usd ?? 0)/1000000).toFixed(6)}` : '未配置价格，金额未知'} · 未确认调用 {detail.usage?.uncertain_calls ?? 0}</p><p className="mt-1 text-xs text-slate-400">费用按管理员配置的单价估算，最终以供应商账单为准。超时或缺少用量的调用保留预算。</p><div className="mt-4 space-y-3">{detail.model_calls.map(c => <div key={c.id} className="rounded-lg border p-3 text-sm"><p>{STAGES[c.stage] ?? c.stage} · {c.provider} / {c.model}</p><p className="mt-1 text-xs text-slate-500">{c.status} · 输入 {c.input_tokens ?? '未知'} / 输出 {c.output_tokens ?? '未知'} · {c.duration_ms ?? '—'} ms</p></div>)}</div></Card>}
        <Card className="p-6"><h3 className="mb-4 flex items-center gap-2 font-semibold"><Activity size={16} />执行时间线</h3><ol className="space-y-4">{detail.events.map(event => <li key={event.id} className="flex gap-3"><div className="mt-1 h-2 w-2 shrink-0 rounded-full bg-emerald-500" /><div><p className="text-sm font-medium">{STAGES[event.stage] ?? event.stage}</p><p className="mt-1 text-xs text-slate-400">{event.created} UTC</p><details className="mt-1 text-xs text-slate-500"><summary className="cursor-pointer">查看事件详情</summary><pre className="mt-2 whitespace-pre-wrap break-all">{event.detail}</pre></details></div></li>)}</ol></Card>
        <Card className="p-6"><h3 className="mb-4 font-semibold">原始证据</h3>{detail.evidence.map(e => <details id={`evidence-${e.id}`} key={e.id} className="mb-3 rounded-lg border border-slate-200 p-4"><summary className="cursor-pointer text-sm font-medium">[{e.id}] {e.title}</summary>{e.url && <p className="mt-2 break-all text-xs text-slate-400">来源：{e.url}</p>}{e.source === 'web' && <p className="mt-2 text-xs text-emerald-700">联网来源 · 采集 {e.retrieved_at ? new Date(e.retrieved_at).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai'}) : '—'}{e.published_date && ` · 来源标注日期 ${e.published_date}`}</p>}<p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-slate-600">{e.text}</p></details>)}</Card>
      </div>}
    </div>
  </div>;
}
