'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import PageHeader from '@/components/PageHeader';
import { Button, Card, Empty, Input, InlineError, Modal } from '@/components/ui';
import { useForm } from 'react-hook-form';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';

interface UsageSummary {
  month: string;
  quotaTokens: string;
  usedTokens: number;
  totalCost: number;
  totalCalls: number;
  failedCalls: number;
  successfulCalls: number;
  reservedTokens: string;
}

function formatNumber(n: number) {
  return new Intl.NumberFormat('en-US').format(n);
}

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const orgId = useAuthStore((s) => s.currentOrgId);
  const hasPerm = useAuthStore((s) => s.hasPerm);
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameError, setRenameError] = useState('');
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<{ name: string }>();
  const [org, setOrg] = useState<any>(null);
  const [usage, setUsage] = useState<UsageSummary | null>(null);

  useEffect(() => {
    let alive = true;
    setOrg(null);
    setUsage(null);
    setRenameOpen(false);
    Promise.all([
      api.get('/organizations/current'),
      api.get('/usage/summary').catch(() => ({ data: null })),
    ]).then(([o, u]) => {
      if (!alive) return;
      setOrg(o.data);
      setUsage(u.data);
    }).catch(() => {});
    return () => { alive = false; };
  }, [orgId]);

  const rename = handleSubmit(async ({ name }) => {
    setRenameError('');
    try {
      const { data } = await api.patch('/organizations', { name: name.trim() });
      if (useAuthStore.getState().currentOrgId !== orgId) return;
      setOrg((current: any) => ({ ...current, name: data.name }));
      setRenameOpen(false);
      await useAuthStore.getState().loadProfile();
    } catch {
      setRenameError('组织名称修改失败，请重试');
    }
  });

  const stats = [
    { label: 'API Keys', value: org?._count?.apiKeys ?? 0, href:'/api-keys' },
    { label: 'Playground 会话', value: org?._count?.chatSessions ?? 0, href:'/playground' },
    { label: '组织成员', value: org?._count?.memberships ?? 0, href:'/members' },
    { label: '本月调用', value: usage ? formatNumber(usage.totalCalls) : '—', href:'/usage' },
  ];

  const quota = usage ? Number(usage.quotaTokens) : 0;
  const used = usage?.usedTokens ?? 0;
  const quotaPct = quota > 0 ? Math.min(100, Math.round((used / quota) * 100)) : null;

  return (
    <div className="p-6">
      <PageHeader
        title={`你好，${user?.name ?? ''}`}
        description={`${org?.name ?? ''} · 大模型控制台`}
      >
        {org && hasPerm('org:edit') && <Button variant="secondary" onClick={() => {
          reset({ name: org.name }); setRenameError(''); setRenameOpen(true);
        }}>修改组织名称</Button>}
      </PageHeader>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {stats.map((s) => (
          <Link key={s.label} href={s.href} aria-label={`查看${s.label}`} className="rounded-xl focus-visible:outline focus-visible:outline-emerald-600"><Card className="p-4 transition hover:border-emerald-300 hover:bg-emerald-50">
            <div className="text-2xl font-semibold text-slate-800">{s.value}</div>
            <div className="text-xs text-slate-500 mt-1">{s.label}</div>
          </Card></Link>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Card className="p-5 lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-700">
              本月 Token 用量{usage ? ` · ${usage.month}` : ''}
            </h2>
            <Link href="/usage" className="text-xs text-emerald-600 hover:underline">
              用量明细
            </Link>
          </div>
          {!usage ? (
            <Empty text="暂无用量数据" />
          ) : (
            <div className="space-y-4">
              {quotaPct !== null && (
                <div>
                  <div className="flex items-center justify-between text-xs text-slate-500 mb-1.5">
                    <span>月度配额</span>
                    <span>
                      {formatNumber(used)} / {formatNumber(quota)}（{quotaPct}%）
                    </span>
                  </div>
                  <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full ${quotaPct >= 90 ? 'bg-red-500' : 'bg-emerald-500'}`}
                      style={{ width: `${Math.max(2, quotaPct)}%` }}
                    />
                  </div>
                </div>
              )}
              <div className="grid grid-cols-3 gap-4">
                <div>
                  <div className="text-lg font-semibold text-slate-800">{formatNumber(used)}</div>
                  <div className="text-xs text-slate-500 mt-0.5">总 Token</div>
                </div>
                <div>
                  <div className="text-lg font-semibold text-slate-800">${usage.totalCost.toFixed(4)}</div>
                  <div className="text-xs text-slate-500 mt-0.5">估算费用</div>
                </div>
                <div>
                  <div className="text-lg font-semibold text-slate-800">
                    {formatNumber(usage.successfulCalls)}
                    {usage.failedCalls > 0 && (
                      <span className="text-red-500 text-sm"> / 失败 {usage.failedCalls}</span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">成功调用</div>
                </div>
              </div>
              {Number(usage.reservedTokens) > 0 && <p className="text-xs text-amber-700">
                另有 {formatNumber(Number(usage.reservedTokens))} Token 预占或待核对。
              </p>}
            </div>
          )}
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-700 mb-4">快速开始</h2>
          <ul className="space-y-3 text-sm text-slate-600">
            <li>
              <Link href="/playground" className="text-emerald-600 hover:underline">
                打开 Playground
              </Link>
              <p className="text-xs text-slate-400 mt-0.5">选择模型，新建会话立即体验对话</p>
            </li>
            <li>
              <Link href="/api-keys" className="text-emerald-600 hover:underline">
                创建 API Key
              </Link>
              <p className="text-xs text-slate-400 mt-0.5">生成 sk-llm- 密钥分发给你的应用</p>
            </li>
            <li>
              <Link href="/usage" className="text-emerald-600 hover:underline">
                查看用量
              </Link>
              <p className="text-xs text-slate-400 mt-0.5">按模型与天聚合 Token、费用与失败率</p>
            </li>
          </ul>
        </Card>
      </div>
      <Modal open={renameOpen} onClose={() => setRenameOpen(false)} title="修改组织名称">
        <form onSubmit={rename} className="space-y-4">
          <Input {...register('name', { required: '请输入组织名称', maxLength: { value: 64, message: '最多 64 个字符' },
            validate: (value) => !!value.trim() || '请输入组织名称' })} maxLength={64} />
          {(errors.name || renameError) && <InlineError message={errors.name?.message || renameError} />}
          <Button type="submit" disabled={isSubmitting}>保存</Button>
        </form>
      </Modal>
    </div>
  );
}
