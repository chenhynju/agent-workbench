'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { Card } from '@/components/ui';
import { useAuthStore } from '@/store/auth';
export default function AgentUsage({month}:{month:string}){
 const org=useAuthStore(s=>s.currentOrgId);const [data,setData]=useState<{month:string;calls:number;tokens:number;estimated_micro_usd:number;uncertain_calls:number}|null>(null);const [failed,setFailed]=useState(false);
 useEffect(()=>{let active=true;setData(null);setFailed(false);const target=month||new Date().toISOString().slice(0,7);api.get(`/workbench/usage/${target}`).then(r=>{if(active)setData(r.data);}).catch(()=>{if(active)setFailed(true);});return()=>{active=false;};},[month,org]);
 return <Card className="mb-6 p-5"><h2 className="font-semibold">Agent 工作台与调研用量</h2><p className="mt-2 text-xs text-slate-500">按当前可见任务统计，与下方对话控制台分别计量；金额为配置费率估算，包含未核对调用的保守预算。</p>{data?<div className="mt-4 grid grid-cols-3 gap-4 text-sm"><p>{data.calls} 次模型调用</p><p>{data.tokens.toLocaleString()} Tokens</p><p>${(data.estimated_micro_usd/1e6).toFixed(6)} · 待核对 {data.uncertain_calls} 次</p></div>:<p className="mt-4 text-sm text-slate-400">{failed?'Agent 账本暂不可用，不能将其视为零用量。':'正在读取 Agent 账本…'}</p>}</Card>;
}
