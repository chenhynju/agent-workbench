'use client';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { Button, Card } from '@/components/ui';

type Policy = { remove_originals: boolean; backup_scope: 'external_pending' | 'registered_local_only' };
type Status = { revision: number; policy: Policy; last_cleanup: { status: string; remaining: string[] } | null };
const REASONS: Record<string, string> = {
  source_assets_retained_without_disposal_consent: '尚未授权删除原件。',
  shared_or_ungoverned_source_reference: '原件仍有其他版本或办公任务引用，已保留。',
  registered_backups_retained_with_source: '登记的备份随共享原件保留。',
  shared_derived_copy_retained: '派生副本仍被有效版本引用。',
  external_backups_and_restore_reconciliation_pending: '外部备份与恢复后的退役记录核对仍待处理。',
  ml_runtime_reclamation_pending: '等待计算进程实际回收后清理模型及副本。',
};

export default function RetentionReview({ id, scopeKey, canManage }: { id: string; scopeKey: string; canManage: boolean }) {
  const [data, setData] = useState<Status | null>(null);
  const [policy, setPolicy] = useState<Policy>({ remove_originals: false, backup_scope: 'external_pending' });
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false); const [refresh, setRefresh] = useState(0);
  const saveRequest = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController(); setData(null); setError('');
    api.get<Status>(`/datasets/${id}/retention`, { signal: controller.signal }).then(r => {
      if (!controller.signal.aborted) { setData(r.data); setPolicy(r.data.policy); }
    }).catch(e => { if (!controller.signal.aborted) setError(e?.response?.status === 404 ? '当前环境尚未提供到期清理服务，暂不能配置清理策略。数据用途与保留时间仍需在上方单独审阅。' : '暂时无法读取清理策略，请稍后重试。'); });
    return () => { controller.abort(); saveRequest.current?.abort(); };
  }, [id, scopeKey, refresh]);
  async function save() {
    if (!data) return;
    const controller = new AbortController(); saveRequest.current = controller; setBusy(true); setError('');
    try {
      await api.post(`/datasets/${id}/retention`, { expected_revision: data.revision, policy }, { signal: controller.signal });
      if (!controller.signal.aborted) setRefresh(v => v + 1);
    } catch { if (!controller.signal.aborted) setError('保存失败，请刷新核对修订号、原件所有权与治理权限。'); }
    finally { if (!controller.signal.aborted) setBusy(false); }
  }
  return <Card className="space-y-3 p-5"><h2 className="font-semibold">到期清理与共享原件</h2>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    {data && <><p className="text-sm">策略修订 {data.revision} · {data.last_cleanup ? `最近处理：${data.last_cleanup.status}` : '尚无清理回执'}</p>
      <label className="block text-sm"><input type="checkbox" checked={policy.remove_originals} disabled={!canManage || busy}
        onChange={e => setPolicy(p => ({ ...p, remove_originals: e.target.checked }))} />
        我授权版本退役且所有引用均释放后，删除本人原件及已登记的本地备份（不可恢复）。</label>
      <label className="block text-sm">备份范围 <select aria-label="备份范围" value={policy.backup_scope} disabled={!canManage || busy}
        onChange={e => setPolicy(p => ({ ...p, backup_scope: e.target.value as Policy['backup_scope'] }))} className="rounded border p-2">
        <option value="external_pending">存在外部或尚未核对的备份</option><option value="registered_local_only">已核对：仅有本平台登记的本地副本</option>
      </select></label>
      <p className="text-xs text-slate-500">仍在使用的版本和办公任务会保留共享原件；计算进程实际回收后才清除模型、预测及登记副本。外部快照不能在此删除。发布策略不会立即删除未到期数据，退役和已执行的删除不能撤销。</p>
      {data.last_cleanup?.remaining.map(reason => <p key={reason} className="text-sm text-amber-800">{REASONS[reason] || reason}</p>)}
      {canManage && <Button disabled={busy} onClick={save}>{busy ? '正在保存…' : '发布清理策略'}</Button>}
    </>}
  </Card>;
}
