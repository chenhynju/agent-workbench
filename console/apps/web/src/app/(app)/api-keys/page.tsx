'use client';
import { useCallback, useEffect, useState } from 'react';
import { KeyRound, Plus, Copy, Check, Pencil, Ban } from 'lucide-react';
import PageHeader from '@/components/PageHeader';
import { Button, Card, Badge, Input, Field, Modal, Empty, InlineError } from '@/components/ui';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';

interface ApiKey {
  id: string;
  name: string;
  keyPrefix: string;
  status: 'ACTIVE' | 'REVOKED';
  lastUsedAt: string | null;
  expiresAt: string | null;
  createdAt: string;
  revokedAt: string | null;
}

function fmt(d: string | null) {
  if (!d) return '—';
  return new Date(d).toLocaleString('zh-CN', { hour12: false });
}

export default function ApiKeysPage() {
  const hasPerm = useAuthStore((s) => s.hasPerm);
  const canManage = hasPerm('apikey:manage');
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [loading, setLoading] = useState(true);
  const [formError, setFormError] = useState('');

  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [saving, setSaving] = useState(false);

  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const [renameTarget, setRenameTarget] = useState<ApiKey | null>(null);
  const [renameValue, setRenameValue] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get('/api-keys');
      setKeys(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openCreate = () => {
    setName('');
    setExpiresAt('');
    setFormError('');
    setCreateOpen(true);
  };

  const submitCreate = async () => {
    setFormError('');
    if (!name.trim()) {
      setFormError('请填写名称');
      return;
    }
    setSaving(true);
    try {
      const payload: Record<string, string> = { name: name.trim() };
      if (expiresAt) payload.expiresAt = new Date(expiresAt).toISOString();
      const { data } = await api.post('/api-keys', payload);
      setCreateOpen(false);
      setCreatedKey(data.plaintextKey);
      setCopied(false);
      await load();
    } catch (e: any) {
      setFormError(e.response?.data?.message || '创建失败');
    } finally {
      setSaving(false);
    }
  };

  const submitRename = async () => {
    if (!renameTarget || !renameValue.trim()) return;
    await api.patch(`/api-keys/${renameTarget.id}`, { name: renameValue.trim() });
    setRenameTarget(null);
    load();
  };

  const revoke = async (k: ApiKey) => {
    if (!confirm(`确认吊销「${k.name}」？吊销后立即失效且不可恢复。`)) return;
    await api.post(`/api-keys/${k.id}/revoke`);
    load();
  };

  const copyKey = async () => {
    if (!createdKey) return;
    await navigator.clipboard.writeText(createdKey);
    setCopied(true);
  };

  return (
    <div className="p-6">
      <PageHeader title="API Keys" description="分发给应用的访问密钥；库中仅保存 SHA-256 哈希，明文只在创建时展示一次。">
        {canManage && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4" /> 新建 Key
          </Button>
        )}
      </PageHeader>

      <Card className="p-0 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">加载中…</div>
        ) : keys.length === 0 ? (
          <div className="p-4">
            <Empty text="还没有 API Key，点击右上角创建" />
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500 border-b border-slate-200 bg-slate-50">
                <th className="px-4 py-2.5 font-medium">名称</th>
                <th className="px-4 py-2.5 font-medium">Key 前缀</th>
                <th className="px-4 py-2.5 font-medium">状态</th>
                <th className="px-4 py-2.5 font-medium">最近使用</th>
                <th className="px-4 py-2.5 font-medium">过期时间</th>
                <th className="px-4 py-2.5 font-medium">创建时间</th>
                <th className="px-4 py-2.5 font-medium text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {keys.map((k) => (
                <tr key={k.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 text-slate-800 font-medium">{k.name}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-500">{k.keyPrefix}</td>
                  <td className="px-4 py-2.5">
                    {k.status === 'ACTIVE' ? <Badge tone="green">有效</Badge> : <Badge tone="red">已吊销</Badge>}
                  </td>
                  <td className="px-4 py-2.5 text-slate-600">{fmt(k.lastUsedAt)}</td>
                  <td className="px-4 py-2.5 text-slate-600">{fmt(k.expiresAt)}</td>
                  <td className="px-4 py-2.5 text-slate-600">{fmt(k.createdAt)}</td>
                  <td className="px-4 py-2.5 text-right whitespace-nowrap">
                    {canManage && k.status === 'ACTIVE' && (
                      <>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setRenameTarget(k);
                            setRenameValue(k.name);
                          }}
                        >
                          <Pencil className="w-3.5 h-3.5" /> 重命名
                        </Button>
                        <Button variant="ghost" size="sm" className="text-red-600 hover:bg-red-50" onClick={() => revoke(k)}>
                          <Ban className="w-3.5 h-3.5" /> 吊销
                        </Button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {/* 新建 */}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="新建 API Key">
        <div className="space-y-4">
          <Field label="名称" hint="用于区分使用场景，如「官网客服机器人」">
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="my-app" />
          </Field>
          <Field label="过期时间（可选）" hint="留空表示永不过期">
            <Input type="datetime-local" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
          </Field>
          <InlineError message={formError} />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>取消</Button>
            <Button onClick={submitCreate} disabled={saving}>
              <KeyRound className="w-4 h-4" /> {saving ? '生成中…' : '生成 Key'}
            </Button>
          </div>
        </div>
      </Modal>

      {/* 明文仅展示一次 */}
      <Modal open={!!createdKey} onClose={() => setCreatedKey(null)} title="Key 已生成，请立即保存">
        <div className="space-y-4">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
            这是唯一一次看到完整 Key 的机会。关闭后无法再次取回，请立刻复制并妥善保存到你的应用配置中。
          </div>
          <div className="flex items-center gap-2">
            <code className="flex-1 break-all rounded-lg bg-slate-900 px-3 py-2 text-xs text-emerald-300">
              {createdKey}
            </code>
            <Button variant="secondary" size="sm" onClick={copyKey}>
              {copied ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}
              {copied ? '已复制' : '复制'}
            </Button>
          </div>
          <div className="flex justify-end">
            <Button onClick={() => setCreatedKey(null)}>我已保存</Button>
          </div>
        </div>
      </Modal>

      {/* 重命名 */}
      <Modal open={!!renameTarget} onClose={() => setRenameTarget(null)} title="重命名 API Key">
        <div className="space-y-4">
          <Field label="名称">
            <Input value={renameValue} onChange={(e) => setRenameValue(e.target.value)} maxLength={60} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setRenameTarget(null)}>取消</Button>
            <Button onClick={submitRename}>保存</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
