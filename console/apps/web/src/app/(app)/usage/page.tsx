'use client';
import { useCallback, useEffect, useState } from 'react';
import PageHeader from '@/components/PageHeader';
import { Card, Badge, Empty, Select, Input } from '@/components/ui';
import { api } from '@/lib/api';
import AgentUsage from '@/components/workbench/AgentUsage';

interface ByModel {
  modelSlug: string;
  calls: number;
  tokensIn: number;
  tokensOut: number;
  tokens: number;
  cost: number;
}

interface ByDay {
  day: string;
  tokens: number;
}

interface Summary {
  month: string;
  quotaTokens: string;
  usedTokens: number;
  tokensIn: number;
  tokensOut: number;
  totalCost: number;
  totalCalls: number;
  failedCalls: number;
  pendingCalls: number;
  unknownCalls: number;
  estimatedCalls: number;
  reservedTokens: string;
  byModel: ByModel[];
  byDay: ByDay[];
}

interface UsageRecord {
  id: string;
  providerSlug: string;
  modelSlug: string;
  tokensIn: number;
  tokensOut: number;
  cost: string | number | null;
  success: boolean;
  status: 'PENDING' | 'SUCCEEDED' | 'FAILED' | 'UNKNOWN';
  usageEstimated: boolean;
  createdAt: string;
  user: { name: string; email: string };
}

const PAGE_SIZE = 15;

const nf = new Intl.NumberFormat('en-US');

export default function UsagePage() {
  const [month, setMonth] = useState('');
  const [summary, setSummary] = useState<Summary | null>(null);
  const [records, setRecords] = useState<UsageRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [model, setModel] = useState('');

  const loadSummary = useCallback(async (m: string) => {
    const { data } = await api.get('/usage/summary', { params: m ? { month: m } : {} });
    setSummary(data);
    return data as Summary;
  }, []);

  const loadRecords = useCallback(
    async (p: number, m: string, mo: string) => {
      const { data } = await api.get('/usage/records', {
        params: { page: p, pageSize: PAGE_SIZE, ...(mo ? { model: mo } : {}), ...(m ? { month: m } : {}) },
      });
      setRecords(data.items);
      setTotal(data.total);
    },
    [],
  );

  useEffect(() => {
    loadSummary(month);
  }, [loadSummary, month]);

  useEffect(() => {
    loadRecords(page, month, model);
  }, [loadRecords, page, month, model]);

  const quota = summary ? Number(summary.quotaTokens) : 0;
  const used = summary?.usedTokens ?? 0;
  const quotaPct = quota > 0 ? Math.min(100, Math.round((used / quota) * 100)) : null;
  const maxDayTokens = summary ? Math.max(1, ...summary.byDay.map((d) => d.tokens)) : 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const costNum = (c: UsageRecord['cost']) =>
    c == null ? 0 : typeof c === 'number' ? c : Number(c);

  return (
    <div className="p-6">
      <PageHeader title="用量与配额" description="UTC 自然月口径的 Token 用量、估算费用与调用流水。">
        <Input
          type="month"
          value={month}
          onChange={(e) => {
            setMonth(e.target.value);
            setPage(1);
          }}
          className="w-44"
        />
      </PageHeader>
      <AgentUsage month={month}/>
      <h2 className="mb-4 text-sm font-semibold text-slate-600">对话控制台用量</h2>

      {!summary ? (
        <Empty text="加载中…" />
      ) : (
        <div className="space-y-4">
          {/* 配额与总览 */}
          <Card className="p-5">
            <div className="grid lg:grid-cols-4 gap-4">
              <div className="lg:col-span-1">
                <div className="text-xs text-slate-500 mb-1.5">
                  月度配额{quota > 0 ? '' : '（未设置上限）'}
                </div>
                <div className="text-2xl font-semibold text-slate-800">{nf.format(used)}</div>
                <div className="text-xs text-slate-400 mt-0.5">
                  {quota > 0 ? `/ ${nf.format(quota)} tokens` : 'tokens 已使用'}
                </div>
                {quotaPct !== null && (
                  <div className="h-2 bg-slate-100 rounded-full overflow-hidden mt-3">
                    <div
                      className={`h-full rounded-full ${quotaPct >= 90 ? 'bg-red-500' : 'bg-emerald-500'}`}
                      style={{ width: `${Math.max(2, quotaPct)}%` }}
                    />
                  </div>
                )}
                {Number(summary.reservedTokens) > 0 && <p className="text-xs text-amber-700 mt-2">
                  当前预占/待核对：{nf.format(Number(summary.reservedTokens))} Token
                </p>}
              </div>
              <div>
                <div className="text-2xl font-semibold text-slate-800">{nf.format(summary.tokensIn)}</div>
                <div className="text-xs text-slate-500 mt-1">输入 Tokens</div>
              </div>
              <div>
                <div className="text-2xl font-semibold text-slate-800">{nf.format(summary.tokensOut)}</div>
                <div className="text-xs text-slate-500 mt-1">输出 Tokens</div>
              </div>
              <div>
                <div className="text-2xl font-semibold text-slate-800">
                  ${summary.totalCost.toFixed(4)}
                </div>
                <div className="text-xs text-slate-500 mt-1">
                  估算费用 · {summary.totalCalls} 次调用
                  {summary.failedCalls > 0 && (
                    <span className="text-red-500">（失败 {summary.failedCalls}）</span>
                  )}
                  {(summary.pendingCalls > 0 || summary.unknownCalls > 0) && <p className="text-amber-700 mt-1">
                    执行中 {summary.pendingCalls} · 待核对 {summary.unknownCalls}
                  </p>}
                  {summary.estimatedCalls > 0 && <p className="mt-1">其中 {summary.estimatedCalls} 次按预占预算估算</p>}
                </div>
              </div>
            </div>
          </Card>

          <div className="grid lg:grid-cols-2 gap-4">
            {/* 按天 */}
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-700 mb-4">按天 Token 用量</h2>
              {summary.byDay.length === 0 ? (
                <Empty text="本月暂无调用" />
              ) : (
                <div className="flex items-end gap-1.5 h-40">
                  {summary.byDay.map((d) => (
                    <div key={d.day} className="flex-1 flex flex-col items-center justify-end gap-1 min-w-0">
                      <span className="text-[9px] text-slate-400 truncate w-full text-center">
                        {d.tokens > maxDayTokens * 0.4 ? nf.format(d.tokens) : ''}
                      </span>
                      <div
                        className="w-full bg-emerald-400/80 rounded-t hover:bg-emerald-500 transition-colors"
                        style={{ height: `${Math.max(4, (d.tokens / maxDayTokens) * 100)}%` }}
                        title={`${d.day}: ${nf.format(d.tokens)}`}
                      />
                      <span className="text-[9px] text-slate-400">{d.day}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            {/* 按模型 */}
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-700 mb-4">按模型聚合</h2>
              {summary.byModel.length === 0 ? (
                <Empty text="本月暂无调用" />
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
                      <th className="py-2 font-medium">模型</th>
                      <th className="py-2 font-medium text-right">调用</th>
                      <th className="py-2 font-medium text-right">Tokens</th>
                      <th className="py-2 font-medium text-right">费用</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {summary.byModel.map((m) => (
                      <tr key={m.modelSlug}>
                        <td className="py-2 font-mono text-xs text-slate-700">{m.modelSlug}</td>
                        <td className="py-2 text-right text-slate-600">{nf.format(m.calls)}</td>
                        <td className="py-2 text-right text-slate-600">{nf.format(m.tokens)}</td>
                        <td className="py-2 text-right text-slate-600">${m.cost.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          {/* 流水 */}
          <Card className="p-0 overflow-hidden">
            <div className="flex items-center justify-between px-4 py-3 border-b border-slate-200">
              <h2 className="text-sm font-semibold text-slate-700">调用流水</h2>
              <Select
                value={model}
                onChange={(e) => {
                  setModel(e.target.value);
                  setPage(1);
                }}
                className="w-52"
              >
                <option value="">全部模型</option>
                {summary.byModel.map((m) => (
                  <option key={m.modelSlug} value={m.modelSlug}>
                    {m.modelSlug}
                  </option>
                ))}
              </Select>
            </div>
            {records.length === 0 ? (
              <div className="p-4">
                <Empty text="暂无流水记录" />
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-slate-500 bg-slate-50">
                    <th className="px-4 py-2.5 font-medium">模型</th>
                    <th className="px-4 py-2.5 font-medium">调用者</th>
                    <th className="px-4 py-2.5 font-medium text-right">输入</th>
                    <th className="px-4 py-2.5 font-medium text-right">输出</th>
                    <th className="px-4 py-2.5 font-medium text-right">费用</th>
                    <th className="px-4 py-2.5 font-medium">状态</th>
                    <th className="px-4 py-2.5 font-medium">时间</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {records.map((r) => (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono text-xs text-slate-700">
                        {r.providerSlug}/{r.modelSlug}
                      </td>
                      <td className="px-4 py-2.5 text-slate-600">
                        <div>{r.user?.name ?? '—'}</div>
                        <div className="text-xs text-slate-400">{r.user?.email}</div>
                      </td>
                      <td className="px-4 py-2.5 text-right text-slate-600">{nf.format(r.tokensIn)}</td>
                      <td className="px-4 py-2.5 text-right text-slate-600">{nf.format(r.tokensOut)}</td>
                      <td className="px-4 py-2.5 text-right text-slate-600">${costNum(r.cost).toFixed(6)}</td>
                      <td className="px-4 py-2.5">
                        {r.status === 'PENDING' ? <Badge tone="blue">执行中</Badge>
                          : r.status === 'UNKNOWN' ? <Badge tone="amber">待核对</Badge>
                          : r.success ? <Badge tone="green">成功</Badge> : <Badge tone="red">失败</Badge>}
                        {r.usageEstimated && <span className="block text-xs text-amber-700 mt-1">用量估算</span>}
                      </td>
                      <td className="px-4 py-2.5 text-xs text-slate-500">
                        {new Date(r.createdAt).toLocaleString('zh-CN', { hour12: false })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <div className="flex items-center justify-between px-4 py-3 border-t border-slate-200 text-xs text-slate-500">
              <span>
                共 {nf.format(total)} 条 · 第 {page}/{totalPages} 页
              </span>
              <div className="flex gap-2">
                <button
                  className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40 hover:bg-slate-50"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  上一页
                </button>
                <button
                  className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40 hover:bg-slate-50"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  下一页
                </button>
              </div>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
