'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';
import { Button, Card } from '@/components/ui';
import GovernanceReview from './GovernanceReview';
import RetentionReview from './RetentionReview';

type Item = { id: string; run_id: string; owner: string; created: string; row_count: number | null };
type Detail = Item & {
  verification: string; compatibility?: string; office_compatibility: string;
  schema: { columns: { name: string; logical_dtype: string; nullable: boolean }[] } | null;
  profile: { columns: { name: string; missing_count: number }[] } | null;
  dataset_ref: { version_id: string; logical_hash: string; file_sha256: string; schema_hash: string } | null;
  eligibility: { status: string; reasons: string[] };
  lineage: { input_assets: { id: string; sha256: string }[] } | null;
};
const REASONS: Record<string, string> = {
  retention_expired: '数据保留期已到，停止读取、训练与导出。',
  usage_not_authorized: '当前治理政策未授权此用途。',
  governance_hash_mismatch: '治理记录完整性检查失败，已阻断。',
  goal_label_and_prediction_time_required: '需要明确目标、标签、样本单位和预测时点。',
  privacy_and_usage_review_required: '敏感字段、训练用途和导出政策尚待审阅。',
  preprocessing_provenance_unknown: '清洗处理历史无法核实，严谨训练需要重建来源。',
  empty_dataset: '数据为空，不能训练。',
  insufficient_supervised_samples: '少于100行，不满足首版监督学习样本门槛。',
  all_null_columns: '存在全空列，需要明确排除或修复。',
  requires_migration: '旧数据无法可靠定位，需要迁移；系统不会猜文件路径。',
  source_not_completed: '来源任务尚未完成。',
  file_hash_mismatch: '文件hash不匹配，已阻断。',
  logical_hash_mismatch: '机器行数据hash不匹配，已阻断。',
  schema_hash_mismatch: '字段schema不匹配，已阻断。',
  source_asset_unavailable: '原始输入引用已失效。',
  invalid_source_row_id: '来源行标识缺失或重复。',
  artifact_unavailable_or_invalid: '机器文件不可用或格式无效。',
  artifact_size_mismatch: '文件大小与登记信息不一致。',
  non_finite_or_invalid_numeric: '数值包含非有限值或无效值。',
  invalid_shape_or_limit: '行列结构不合法或超出数据检查上限。',
};
const NO_COLUMNS: { name: string; logical_dtype: string }[] = [];
const TABS = [['overview', '概览'], ['fields', '字段与质量'], ['governance', '用途与保留'], ['lineage', '技术溯源']] as const;
type Tab = typeof TABS[number][0];
function createdAt(value: string) {
  const normalized = /Z$|[+-]\d\d:\d\d$/.test(value) ? value : value.replace(' ', 'T') + 'Z';
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? '时间待核对' : date.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });
}
function message(error: unknown) {
  const e = error as { response?: { data?: { message?: string } }; message?: string };
  return e.response?.data?.message || e.message || '请求失败';
}

export default function Datasets({ runId = '' }: { runId?: string }) {
  const org = useAuthStore(s => s.currentOrgId);
  const actor = useAuthStore(s => s.user?.id);
  const canRead = useAuthStore(s => s.hasPerm('datasets:read'));
  const canManage = useAuthStore(s => s.hasPerm('datasets:manage'));
  const canReadExperiments = useAuthStore(s => s.hasPerm('experiments:read'));
  const viewKey = JSON.stringify([org, actor, canRead, runId]);
  const [loadedKey, setLoadedKey] = useState('');
  const [items, setItems] = useState<Item[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [selected, setSelected] = useState('');
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [reload, setReload] = useState(0);
  const [tab, setTab] = useState<Tab>('overview');
  const [search, setSearch] = useState('');
  const [detailRefresh, setDetailRefresh] = useState(0);
  const [notice, setNotice] = useState('');
  const generation = useRef(0);
  useEffect(() => {
    const ticket = ++generation.current;
    const controller = new AbortController();
    setLoadedKey(viewKey);
    setItems([]); setNext(null); setSelected(''); setDetail(null); setError(''); setLoading(false); setSearch(''); setTab('overview'); setNotice('');
    if (org && actor && canRead) {
      setLoading(true);
      api.get<{ items: Item[]; next_cursor: string | null }>('/datasets', {
        params: { limit: 20, ...(runId ? { run_id: runId } : {}) }, signal: controller.signal,
      }).then(r => {
        if (ticket !== generation.current) return;
        setItems(r.data.items); setNext(r.data.next_cursor);
        if (runId && r.data.items.length) setSelected(r.data.items[0].id);
      }).catch(e => { if (!controller.signal.aborted && ticket === generation.current) setError(message(e)); })
        .finally(() => { if (ticket === generation.current) setLoading(false); });
    }
    return () => { controller.abort(); generation.current = ticket + 1; };
  }, [org, actor, canRead, runId, reload, viewKey]);
  useEffect(() => {
    const controller = new AbortController(); const ticket = generation.current;
    setDetail(null); setDetailLoading(false);
    if (selected && canRead && org && actor) {
      setDetailLoading(true);
      api.get<Detail>(`/datasets/${selected}`, { signal: controller.signal }).then(r => {
        if (!controller.signal.aborted && ticket === generation.current) setDetail(r.data);
      }).catch(e => { if (!controller.signal.aborted && ticket === generation.current) setError(message(e)); })
        .finally(() => { if (!controller.signal.aborted && ticket === generation.current) setDetailLoading(false); });
    }
    return () => controller.abort();
  }, [selected, org, actor, canRead, detailRefresh]);
  async function more() {
    if (!next || loading) return;
    const ticket = generation.current; setLoading(true); setError('');
    try {
      const r = await api.get<{ items: Item[]; next_cursor: string | null }>('/datasets', {
        params: { limit: 20, cursor: next, ...(runId ? { run_id: runId } : {}) },
      });
      if (ticket !== generation.current) return;
      setItems(v => [...v, ...r.data.items]); setNext(r.data.next_cursor);
    } catch (e) { if (ticket === generation.current) setError(message(e)); }
    finally { if (ticket === generation.current) setLoading(false); }
  }
  if (!canRead) return <div className="p-8 text-slate-500">你没有当前组织的数据版本读取权限。</div>;
  if (loadedKey !== viewKey) return <div className="p-8" role="status">正在加载当前组织的数据版本…</div>;
  const visibleItems = items.filter(item => `${item.id} ${item.row_count ?? ''} ${createdAt(item.created)}`.includes(search.trim()));
  return <div className="mx-auto max-w-[1440px] space-y-6 p-4 md:p-8">
    <div className="flex flex-wrap items-center justify-between gap-4"><div><h1 className="text-2xl font-semibold">数据版本</h1>
      <p className="mt-2 text-sm text-slate-600">核对清洗结果、管理使用范围，再复用于下一次分析。</p></div>
      <div className="flex shrink-0 gap-2"><Link href="/analytics" className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white">新建数据分析</Link><Button variant="secondary" onClick={() => setReload(v => v + 1)}>刷新</Button></div></div>
    {runId && <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"><span>正在查看所选分析生成的数据版本</span><Link href="/datasets" className="font-medium underline">查看全部版本</Link></div>}
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
    {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{notice}</p>}
    {loading && <p role="status">正在加载数据版本…</p>}
    {!loading && !items.length && <Card className="p-6"><p>当前没有可见的已完成清洗数据版本。</p>
      <Link href="/analytics" className="mt-3 inline-block text-emerald-700">前往数据分析，生成清洗版本</Link></Card>}
    <div className="grid items-start gap-6 lg:grid-cols-[270px_minmax(0,1fr)]"><aside className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between"><h2 className="font-semibold">版本库</h2><span className="text-xs text-slate-500">已加载 {items.length} 个</span></div>
      <input type="search" aria-label="搜索已加载版本" placeholder="按版本编号、行数或时间查找" value={search} onChange={e => setSearch(e.target.value)} className="w-full rounded-lg border border-slate-200 bg-slate-50 p-2 text-sm" />
      {visibleItems.map(item => <button key={item.id} aria-pressed={selected === item.id} onClick={() => { setSelected(item.id); setTab('overview'); setError(''); setNotice(''); }}
        className={`w-full rounded-xl border p-4 text-left transition focus-visible:outline focus-visible:outline-emerald-600 ${selected === item.id ? 'border-emerald-600 bg-emerald-50' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
        <p className="font-medium">清洗版本 · {item.row_count ?? '待核对'} 行</p><p className="mt-2 text-xs text-slate-500">{createdAt(item.created)}</p><p className="mt-1 font-mono text-xs text-slate-400">{item.id.slice(0, 8)}</p>
      </button>)}{next && <Button variant="secondary" disabled={loading} onClick={more}>加载更多</Button>}</aside>
      <div className="min-w-0 space-y-4">{detailLoading && <p role="status">正在核对数据完整性…</p>}
        {!selected && items.length > 0 && <Card className="flex min-h-[380px] flex-col items-center justify-center p-8 text-center"><h2 className="text-xl font-semibold">选择一个版本，查看数据详情</h2><p className="mt-3 max-w-md text-sm leading-6 text-slate-500">左侧是你有权访问的清洗结果。选中后可核对字段、审阅用途与保留时间，或返回来源分析。</p></Card>}
        {search && !visibleItems.length && <p className="text-sm text-slate-500">已加载版本中没有匹配项。可清空搜索或加载更多。</p>}
        {detail && <><div className="rounded-xl border border-slate-200 bg-white p-5"><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-xl font-semibold">清洗版本 · {detail.row_count ?? '待核对'} 行</h2><p className="mt-2 text-sm text-slate-500">{createdAt(detail.created)}</p></div><span className={`rounded-full px-3 py-1 text-xs font-medium ${detail.verification === 'verified' ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'}`}>{detail.verification === 'verified' ? '完整性核验通过' : '暂不可使用'}</span></div></div>
          <nav aria-label="数据版本详情" className="flex gap-1 overflow-x-auto rounded-xl bg-slate-100 p-1">{TABS.map(([value, label]) => <button key={value} type="button" aria-current={tab === value ? 'page' : undefined} onClick={() => setTab(value)} className={`shrink-0 rounded-lg px-4 py-2.5 text-sm font-medium ${tab === value ? 'bg-white text-emerald-800 shadow-sm' : 'text-slate-600 hover:bg-white/60'}`}>{label}</button>)}</nav></>}
        {detail && tab === 'overview' && <><div className="grid grid-cols-3 gap-3">{[[detail.row_count ?? '—', '数据行'], [detail.schema?.columns.length ?? '—', '字段'], [detail.lineage?.input_assets.length ?? '—', '来源文件']].map(([value, label]) => <Card key={String(label)} className="p-4"><p className="text-2xl font-semibold">{value}</p><p className="mt-1 text-xs text-slate-500">{label}</p></Card>)}</div><Card className="p-5"><h2 className="font-semibold">核验与使用边界</h2>
          <p className="mt-3 text-sm">机器数据：{detail.verification === 'verified' ? '核验通过' : '已阻断'}</p>
          <p className="mt-2 text-sm">办公兼容：{detail.office_compatibility === 'awaiting_compatibility' ? '待WPS与Microsoft实际验收' : detail.office_compatibility}</p>
          <p className="mt-2 text-sm text-slate-600">在「字段与质量」核对字段含义，在「用途与保留」管理访问范围和截止时间。</p><div className="mt-4 flex flex-wrap gap-3"><Link href={`/analytics?run_id=${detail.run_id}`} className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white">打开来源分析 →</Link><Button variant="secondary" onClick={() => setTab('fields')}>核对字段</Button><Button variant="secondary" onClick={() => setTab('governance')}>审阅用途与保留</Button></div>
          {detail.verification==='verified'&&canReadExperiments&&<Link href={`/experiments?dataset=${detail.id}`} className="mt-3 inline-block text-emerald-700">审阅机器学习实验方案 →</Link>}
          <details className="mt-4 rounded-lg bg-amber-50 p-3"><summary className="cursor-pointer text-sm font-medium text-amber-900">后续实验的使用条件（{detail.eligibility.reasons.length} 项）</summary><ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-amber-800">{detail.eligibility.reasons.map(reason => <li key={reason}>{REASONS[reason] || reason}</li>)}</ul><p className="mt-3 text-xs text-slate-600">生产训练尚未启用。查看数据不代表已满足实验条件。</p></details></Card></>}
          {detail && tab === 'fields' && detail.schema && <Card className="overflow-x-auto p-5"><h2 className="mb-3 font-semibold">字段与数据质量</h2>
            <table className="w-full text-left text-sm"><thead><tr><th>字段</th><th>机器类型</th><th>允许空值</th><th>当前缺失</th></tr></thead>
              <tbody>{detail.schema.columns.map(column => <tr key={column.name} className="border-t"><td className="py-2">{column.name}</td><td>{column.logical_dtype}</td><td>{column.nullable ? '是' : '否'}</td><td>{detail.profile?.columns.find(c => c.name === column.name)?.missing_count ?? '—'}</td></tr>)}</tbody></table>
            <p className="mt-3 text-xs text-slate-500">来源row_id禁止作为训练特征。数值字符串按类型解析；ID保持文本。</p></Card>}
          {detail && tab === 'fields' && !detail.schema && <Card className="p-5 text-sm text-slate-600">当前无法读取字段，请在「用途与保留」检查查看授权，或联系数据创建者处理失效来源。</Card>}
          {detail && tab === 'governance' && <><GovernanceReview key={`${viewKey}:${detail.id}`} id={detail.id} columns={detail.schema?.columns || NO_COLUMNS}
            scopeKey={viewKey} canManage={canManage && detail.owner === actor} onSaved={() => { setNotice('用途与保留时间已保存，正在重新核对当前版本。'); setDetailRefresh(v => v + 1); }} />
            <RetentionReview key={`${viewKey}:${detail.id}:retention`} id={detail.id} scopeKey={viewKey} canManage={canManage && detail.owner === actor} /></>}
          {detail && tab === 'lineage' && <Card className="space-y-3 p-5 text-sm"><h2 className="font-semibold">来源与校验凭证</h2><p className="text-slate-500">用于追踪版本与核对完整性，通常无需复制这些技术编号。</p><p className="break-all">来源任务：{detail.run_id}</p></Card>}
          {detail && tab === 'lineage' && detail.dataset_ref && <Card className="space-y-2 break-all p-5 text-xs text-slate-600"><h2 className="text-base font-semibold">冻结引用</h2>
            <p>版本：{detail.dataset_ref.version_id}</p><p>文件sha256：{detail.dataset_ref.file_sha256}</p><p>行数据hash：{detail.dataset_ref.logical_hash}</p><p>schema hash：{detail.dataset_ref.schema_hash}</p>
            <p>来源任务：{detail.run_id}</p><p>原始输入：{detail.lineage?.input_assets.length ?? 0}个授权引用</p>
            {detail.compatibility === 'verified_legacy' && <p>旧manifest已通过登记产物核验；持久schema与治理修订见上方记录。</p>}</Card>}
      </div></div>
  </div>;
}
