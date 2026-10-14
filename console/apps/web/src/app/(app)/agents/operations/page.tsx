'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';

type Alert = { id: string; summary: string; rule: string; severity: string; status: string; run_id?: string; value?: string | number; ts?: number; first_seen?: number; resolved_at?: number; event?: string };
type Log = { id: string; ts: number; service: string; event: string; level: string; run_id?: string; trace_id?: string; stage?: string; status?: string; error_code?: string; duration_ms?: number; status_code?: number };
type Snapshot = { configured: boolean; stale: boolean; generated_at?: number; metrics: Record<string, number | boolean | null>; alerts: Alert[]; alert_events?: Alert[]; logs: Log[] };
const when = (value?: number) => value ? new Date(value * 1000).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) : '—';
const level = (value: string) => ({ critical: '严重', warning: '警告', error: '错误', warn: '警告', info: '信息' }[value] || value);

export default function OperationsPage() {
  const org = useAuthStore(s => s.currentOrgId);
  const hasPerm = useAuthStore(s => s.hasPerm);
  const perms = useAuthStore(s => s.perms);
  const roles = useAuthStore(s => s.roleKeys);
  const version = perms.join(',') + roles.join(',');
  const [rawSnapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [dataOrg, setDataOrg] = useState<string | null>(null);
  const snapshot = dataOrg === org ? rawSnapshot : null;
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [errorsOnly, setErrorsOnly] = useState(false);
  useEffect(() => {
    setSnapshot(null); setError('');
    if (!org || !hasPerm('agent:observe')) return;
    let active = true;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (!active) return;
      try {
        if (!document.hidden) {
          const { data } = await api.get<Snapshot>('/agents/operations', { signal: controller.signal });
          if (active) { setSnapshot(data); setDataOrg(org); setError(''); }
        }
      } catch {
        if (active) setError('读取告警日志失败，请检查权限或稍后刷新。');
      } finally {
        if (active) timer = setTimeout(poll, 15000);
      }
    }
    void poll();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [org, hasPerm, version, refresh]);
  if (!hasPerm('agent:observe')) return <div className="p-8">告警与集中日志仅对有可观测权限的管理员开放。</div>;
  const metrics = snapshot?.metrics || {};
  const firing = snapshot?.alerts.filter(a => a.status === 'firing') || [];
  const logs = snapshot?.logs.filter(l => !errorsOnly || ['error', 'warn'].includes(l.level)) || [];
  return <main className="p-6 space-y-6">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-2xl font-semibold">告警与集中日志</h1><p className="text-sm text-slate-500">本组织业务日志与共享服务健康 · 北京时间 · 每 15 秒刷新</p></div>
      <div className="flex gap-4"><Link href="/agents" className="text-emerald-700">返回工作流</Link><button className="border rounded px-3 py-1" onClick={() => setRefresh(v => v + 1)}>刷新</button></div>
    </header>
    {error && <p role="alert" className="bg-red-50 p-3 text-red-700">{error}</p>}
    {snapshot && (!snapshot.configured || snapshot.stale) && <p role="alert" className="bg-amber-50 p-3 text-amber-800">{!snapshot.configured ? '日志收集服务尚未配置或不可读取。' : '监控快照超过 60 秒未更新，请检查收集服务。'}</p>}
    <p className="text-sm text-slate-500">最近采集：{when(snapshot?.generated_at)} · 当前触发告警：{firing.length}</p>
    <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      {[['公网链路', metrics.public_ready === true ? '正常' : '待检查'], ['执行服务', metrics.execution_ready === true ? '正常' : '待检查'], ['在线 Worker', `${metrics.workers_alive ?? '—'} / ${metrics.workers_expected ?? 2}`], ['最近备份', metrics.backup_age_hours == null ? '待检查' : `${metrics.backup_age_hours} 小时前`], ['CPU', `${metrics.cpu_percent ?? '—'}%`], ['内存', `${metrics.memory_percent ?? '—'}%`], ['磁盘', `${metrics.disk_percent ?? '—'}%`], ['数据库', metrics.database_ready === true ? '正常' : '待检查']].map(([name, value]) => <div key={name} className="rounded-xl border bg-white p-4"><p className="text-sm text-slate-500">{name}</p><p className="text-xl font-semibold mt-2">{value}</p></div>)}
    </section>
    <section className="rounded-xl border bg-white p-4"><h2 className="text-lg font-semibold">当前告警</h2>{firing.length === 0 ? <p className="text-slate-500 mt-3">{snapshot?.configured && !snapshot.stale ? '当前没有触发中的告警。' : '等待有效监控数据。'}</p> : <ul className="space-y-3 mt-3">{firing.map(a => <li key={a.id} className="border-l-4 border-red-400 bg-red-50 p-3"><strong>{level(a.severity)} · {a.summary}</strong><p className="text-sm">规则：{a.rule} · 首次触发：{when(a.first_seen)} {a.run_id && `· 运行 ${a.run_id}`}</p>{a.value != null && <p className="text-sm">记录值：{String(a.value)}</p>}</li>)}</ul>}</section>
    <section className="rounded-xl border bg-white p-4 overflow-x-auto"><h2 className="text-lg font-semibold mb-3">告警记录：触发与恢复</h2><table className="w-full text-sm text-left"><thead><tr className="border-b"><th className="p-2">时间</th><th>状态</th><th>级别</th><th>规则与说明</th></tr></thead><tbody>{snapshot?.alert_events?.map(a => <tr key={a.id} className="border-b"><td className="p-2 whitespace-nowrap">{when(a.ts)}</td><td>{a.event === 'alert_firing' ? '触发' : '恢复'}</td><td>{level(a.severity)}</td><td className="p-2">{a.summary}<p className="text-xs text-slate-500">{a.rule}{a.run_id && ` · ${a.run_id}`}</p></td></tr>)}</tbody></table>{!snapshot?.alert_events?.length && <p className="text-slate-500 mt-3">尚无告警记录。</p>}</section>
    <section className="rounded-xl border bg-white p-4 overflow-x-auto"><div className="flex justify-between mb-3"><h2 className="text-lg font-semibold">集中日志</h2><label className="text-sm"><input type="checkbox" checked={errorsOnly} onChange={e => setErrorsOnly(e.target.checked)} /> 仅错误与警告</label></div><p className="text-xs text-slate-500 mb-3">最近可见 200 条；保留事件类型、运行 ID、请求 ID 与错误代码，不显示密钥或业务正文。</p><table className="w-full text-sm text-left"><thead><tr className="border-b"><th className="p-2">时间</th><th>服务 / 级别</th><th>事件</th><th>定位信息</th></tr></thead><tbody>{logs.map(l => <tr key={l.id} className="border-b align-top"><td className="p-2 whitespace-nowrap">{when(l.ts)}</td><td className="p-2">{l.service}<p>{level(l.level)}</p></td><td className="p-2">{l.event}<p className="text-xs">{l.stage} {l.status} {l.status_code} {l.duration_ms != null && `${l.duration_ms}ms`}</p></td><td className="p-2 text-xs break-all">{l.run_id && <p>运行：{l.run_id}</p>}{l.trace_id && <p>请求：{l.trace_id}</p>}{l.error_code && <p className="text-red-700">{l.error_code}</p>}</td></tr>)}</tbody></table>{logs.length === 0 && <p className="text-slate-500 mt-3">暂无匹配的日志。</p>}</section>
  </main>;
}
