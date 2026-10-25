'use client';

import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { Button, Card } from '@/components/ui';
import { initialGovernanceFields, type GovernanceColumn } from '@/lib/dataset-governance';

type Column = GovernanceColumn;
type Dictionary = { schema_version: number; columns: Column[]; allowed_purposes: string[]; expires_at: number };
type Governance = { revision: number; governance_hash: string | null; status: string; dictionary: Dictionary | null };
const PURPOSES = [['view', '查看'], ['train', '训练'], ['llm_profile', '向团队模型发送字段统计'],
  ['export_raw', '导出数据与报表'], ['export_model', '导出模型'], ['predict', '批量预测']];

export default function GovernanceReview({ id, columns, canManage, scopeKey, onSaved }: {
  id: string; columns: { name: string; logical_dtype: string }[]; canManage: boolean; scopeKey: string; onSaved?: () => void;
}) {
  const [revision, setRevision] = useState(0);
  const [hash, setHash] = useState<string | null>(null);
  const [fields, setFields] = useState<Column[]>([]);
  const [purposes, setPurposes] = useState<string[]>([]);
  const [expiry, setExpiry] = useState('');
  const [status, setStatus] = useState('加载中');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const activeSave = useRef<AbortController | null>(null);
  useEffect(() => () => activeSave.current?.abort(), []);
  useEffect(() => {
    const load = new AbortController();
    setReady(false); setError('');
    api.get<Governance>(`/datasets/${id}/governance`, { signal: load.signal }).then(({ data }) => {
      if (load.signal.aborted) return;
      setRevision(data.revision); setHash(data.governance_hash);
      setStatus(data.status === 'expired' ? '已到期，禁止新用途' : data.revision ? '已发布' : '尚未配置');
      setFields(data.dictionary?.columns || initialGovernanceFields(columns));
      setPurposes(data.dictionary?.allowed_purposes || ['view']);
      setExpiry(data.dictionary ? new Date(data.dictionary.expires_at * 1000).toISOString().slice(0, 16) : '');
      setReady(true);
    }).catch(() => { if (!load.signal.aborted) setError('治理记录读取失败，请刷新后重试。'); });
    return () => load.abort();
  }, [id, scopeKey, columns, refresh]);
  function change(index: number, key: keyof Column, value: string) {
    setFields(current => current.map((field, i) => i === index ? { ...field, [key]: value || null } : field));
  }
  async function save() {
    const controller = new AbortController();
    activeSave.current = controller;
    const expires = new Date(expiry + 'Z').getTime() / 1000;
    if (!Number.isFinite(expires) || expires <= Date.now() / 1000) { setError('请选择未来的保留截止时间（UTC）。'); return; }
    setBusy(true); setError('');
    try {
      await api.post(`/datasets/${id}/governance`, { expected_revision: revision,
        dictionary: { schema_version: 1, columns: fields, allowed_purposes: purposes, expires_at: expires } }, { signal: controller.signal });
      if (!controller.signal.aborted) { setRefresh(v => v + 1); onSaved?.(); }
    } catch (e) {
      if (!controller.signal.aborted) {
        const code = (e as { response?: { status: number } }).response?.status;
        setError(code === 409 ? '版本或来源已改变，请刷新并重新审阅。' : code === 422 ? '请检查字段角色、标签定义、隐私和可用时点。' : '保存失败，需数据治理权限及来源创建者身份。');
      }
    } finally { if (!controller.signal.aborted) setBusy(false); }
  }
  return <Card className="space-y-4 overflow-x-auto p-5">
    <h2 className="font-semibold">字段字典与用途授权</h2>
    <p className="text-sm">{status} · 修订 {revision}</p>
    <p className="text-sm leading-6 text-slate-500">先定义字段含义，再选择允许的使用方式。保存后发布新修订，已有实验需要重新确认。</p>
    {hash && <details className="text-xs text-slate-500"><summary className="cursor-pointer">查看治理校验编号</summary><p className="mt-2 break-all">{hash}</p></details>}
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {ready && <><table className="w-full min-w-[650px] text-left text-sm"><thead><tr>
      <th>字段 / 类型</th><th>业务定义 / 标签定义</th><th>角色 / 单位</th><th>隐私 / 预测时点</th>
    </tr></thead><tbody>{fields.map((field, i) => <tr key={field.name} className="border-t align-top">
      <td className="py-3">{field.name}<p className="text-xs text-slate-500">{field.logical_dtype}</p></td>
      <td className="space-y-2 p-2"><input aria-label={`${field.name}业务定义`} disabled={!canManage || busy} className="w-full rounded border p-2" value={field.definition || ''} onChange={e => change(i, 'definition', e.target.value)} />
        {field.role === 'target' && <input aria-label={`${field.name}标签定义`} placeholder="标签来源和口径（必填）" disabled={!canManage || busy} className="w-full rounded border p-2" value={field.label_definition || ''} onChange={e => change(i, 'label_definition', e.target.value)} />}</td>
      <td className="space-y-2 p-2"><select aria-label={`${field.name}角色`} disabled={!canManage || busy} className="w-full rounded border p-2" value={field.role} onChange={e => change(i, 'role', e.target.value)}>
        {[['unassigned', '待审阅'], ['feature', '特征'], ['target', '标签'], ['entity', '实体ID'], ['time', '时间'], ['excluded', '排除']].map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select>
        <input aria-label={`${field.name}单位`} placeholder="单位" disabled={!canManage || busy} className="w-full rounded border p-2" value={field.unit || ''} onChange={e => change(i, 'unit', e.target.value)} /></td>
      <td className="space-y-2 p-2"><select aria-label={`${field.name}隐私`} disabled={!canManage || busy} className="w-full rounded border p-2" value={field.privacy} onChange={e => change(i, 'privacy', e.target.value)}>
        {[['unreviewed', '待审阅'], ['public', '公开'], ['internal', '内部'], ['sensitive', '敏感']].map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select>
        <select aria-label={`${field.name}可用时点`} disabled={!canManage || busy} className="w-full rounded border p-2" value={field.available_at} onChange={e => change(i, 'available_at', e.target.value)}>
          {[['unknown', '时点未知'], ['before_prediction', '预测前已知'], ['after_prediction', '预测后产生']].map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select></td>
    </tr>)}</tbody></table>
      <div className="flex flex-wrap gap-4">{PURPOSES.map(([value, label]) => <label key={value} className="text-sm"><input type="checkbox" disabled={!canManage || busy} checked={purposes.includes(value)} onChange={e => setPurposes(current => e.target.checked ? [...current, value] : current.filter(v => v !== value))} /> {label}</label>)}</div>
      <label className="block text-sm">保留截止时间（UTC）<input type="datetime-local" disabled={!canManage || busy} className="ml-3 rounded border p-2" value={expiry} onChange={e => setExpiry(e.target.value)} /></label>
      <p className="text-xs text-slate-500">保存会发布新修订并使旧实验确认失效。已配置政策会约束读取和下载；到期清理由独立本地程序执行。原件及备份的处理策略见下方，生产训练保持关闭。</p>
      {canManage && <Button disabled={busy} onClick={save}>{busy ? '正在核验并保存…' : '发布治理版本'}</Button>}
    </>}
  </Card>;
}
