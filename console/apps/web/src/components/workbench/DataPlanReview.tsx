'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';
import { Button, Card, Textarea } from '@/components/ui';

type Operation={op:string;column?:string;target?:string;dtype?:string;date_format?:string;keys?:string[];keep?:string;on_error?:string;comparison?:string;value?:unknown;left?:string;right?:string;arithmetic?:string;decimals?:number|null};
type Plan = {title:string;sources:{index:number;sheet:string|null;header_row:number;include_hidden:boolean;encoding:string}[];operations:Operation[];
  join?:{source:{index:number;sheet:string|null};left_keys:string[];right_keys:string[];how:string;cardinality:string}|null;
  chart:string;chart_metric?:string|null;group_by:string[];metrics:{column:string;label:string;aggregation:string;missing_policy:string;decimals:number;rounding_policy:string}[];assumptions:string[];questions:string[];refresh_contract:string};
const OP_NAMES:Record<string,string>={trim:'去除首尾空白',rename:'重命名',cast:'转换类型',date:'解析日期',dedupe:'检查重复',filter:'筛选',derive:'派生计算'};
function describe(op:Operation){let rule=op.column||'';if(op.op==='dedupe')rule=`${op.keys?.join('、')} · ${op.keep==='mark'?'只标记候选，不删除':op.keep==='first'?'保留输入顺序第一条':'保留输入顺序最后一条'}`;
 if(op.op==='rename')rule+=` → ${op.target}`;if(op.op==='cast')rule+=` → ${op.dtype}`;if(op.op==='date')rule+=` · 格式 ${op.date_format}`;
 if(op.op==='filter')rule+=` ${op.comparison} ${op.value===null||op.value===undefined?'':JSON.stringify(op.value)}`;
 if(op.op==='derive')rule=`${op.target} = ${op.left} ${op.arithmetic} ${op.right}${op.decimals!==null&&op.decimals!==undefined?` · 舍入到${op.decimals}位`:''}`;
 if(['cast','date','derive'].includes(op.op))rule+=op.on_error==='quarantine'?' · 失败行隔离':' · 失败时阻断';return `${OP_NAMES[op.op]||op.op}：${rule}`;}
type Snapshot={id:string;status:string;plan:Plan|null;plan_hash:string|null;revision:number|null;expires:number|null};
function message(error:unknown){const e=error as {response?:{data?:{message?:string}};message?:string};return e.response?.data?.message||e.message||'方案操作失败';}
export function DataPlanReview({id,status,owner,inputNames,onChanged}:{id:string;status:string;owner:string;inputNames:string[];onChanged:()=>Promise<void>}){
 const org=useAuthStore(s=>s.currentOrgId);const me=useAuthStore(s=>s.user?.id);const hasPerm=useAuthStore(s=>s.hasPerm);
 const [data,setData]=useState<Snapshot|null>(null);const [json,setJson]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [confirmed,setConfirmed]=useState(false);
 const scope=useRef(`${org}:${id}`);scope.current=`${org}:${id}`;
 const load=useCallback(async()=>{const captured=`${org}:${id}`;const {data:next}=await api.get<Snapshot>(`/workbench/data-plans/${id}`);if(scope.current!==captured)return;setData(next);setJson(next.plan?JSON.stringify(next.plan,null,2):'');setConfirmed(false);},[id,org]);
 useEffect(()=>{let active=true;load().catch(e=>{if(active)setError(message(e));});return()=>{active=false;};},[load,status]);
 const editable=hasPerm('agent:create')&&me===owner&&['waiting_confirmation','waiting_input'].includes(status);
 async function save(){if(!data?.revision)return;setBusy(true);setError('');const captured=`${org}:${id}`;try{await api.post(`/workbench/data-plans/${id}/revise`,{revision:data.revision,plan:JSON.parse(json)});if(scope.current!==captured)return;await load();await onChanged();}catch(e){if(scope.current===captured)setError(message(e));}finally{setBusy(false);}}
 async function execute(){if(!data?.revision||!data.plan_hash)return;setBusy(true);setError('');const captured=`${org}:${id}`;try{await api.post(`/workbench/data-plans/${id}/confirm`,{revision:data.revision,plan_hash:data.plan_hash});if(scope.current!==captured)return;setConfirmed(false);await onChanged();}catch(e){if(scope.current===captured)setError(message(e));}finally{setBusy(false);}}
 return <Card className="p-5"><h3 className="font-semibold">清洗与报表方案</h3>{error&&<p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}{!data?.plan?<p className="mt-3 text-sm text-slate-500">正在识别数据并制定方案；此时尚未执行清洗。</p>:<>
 <p className="mt-3 text-sm">{data.plan.title} · 版本 {data.revision} · 快照报表</p>
 <div className="mt-3 space-y-2 text-sm text-slate-600">{data.plan.sources.map((source,i)=><p key={i}>来源 {source.index+1}：{inputNames[source.index]||'输入文件'} · {source.sheet||'CSV/单Sheet'} · 表头第 {source.header_row} 行 · {source.include_hidden?'明确包含隐藏数据':'不读取隐藏数据'} · CSV编码 {source.encoding}</p>)}
 {data.plan.join&&<p>关联来源 {data.plan.join.source.index+1}：{inputNames[data.plan.join.source.index]||'输入文件'} · {data.plan.join.source.sheet||'CSV/单Sheet'} · {data.plan.join.left_keys.join('、')} → {data.plan.join.right_keys.join('、')} · {data.plan.join.how==='left'?'左连接，保留未匹配主表行':'内连接，排除未匹配行'} · {data.plan.join.cardinality==='one_to_one'?'一对一':'多对一，右键必须唯一'}</p>}
 {data.plan.operations.map((op,i)=><p key={i}>操作 {i+1}：{describe(op)}</p>)}
 <p>分组：{data.plan.group_by.join('、')||'不分组'} · 图表：{({bar:'柱状图',line:'折线图',scatter:'散点图',none:'不生成图表'} as Record<string,string>)[data.plan.chart]||data.plan.chart}{data.plan.chart!=='none'&&` · 指标 ${data.plan.chart_metric||data.plan.metrics[0]?.label||'无'}`}</p>
 {data.plan.metrics.map(m=><p key={m.label}>指标：{m.label} = {m.aggregation}({m.column}) · 缺失值：{m.aggregation==='count'?'统计非空值':m.missing_policy==='fail'?'阻断并提示':'已明确允许省略'} · 精度 {m.decimals} · {m.rounding_policy==='group_round'?'允许分组舍入':'源值超精度时阻断'}</p>)}
 {data.plan.assumptions.map((note,i)=><p key={i}>口径：{note}</p>)}{data.plan.questions.map((q,i)=><p key={i} className="text-amber-700">待补充：{q}</p>)}</div>
 {editable&&<><details className="mt-4"><summary className="cursor-pointer text-sm">修改结构化方案</summary><Textarea aria-label="结构化清洗方案" className="mt-3 font-mono text-xs" rows={14} value={json} onChange={e=>{setJson(e.target.value);setConfirmed(false);}}/><Button variant="secondary" className="mt-2" disabled={busy} onClick={save}>校验并保存新版本</Button></details>
 <label className="mt-4 flex gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>我已核对数据来源、去重和计算口径，允许执行此版本。</label>
 <Button className="mt-3" disabled={busy||!confirmed||!!data.plan.questions.length||json!==JSON.stringify(data.plan,null,2)} onClick={execute}>{busy?'正在提交…':'确认并执行'}</Button>
 <p className="mt-3 text-xs leading-6 text-slate-500">未保存的修改不能确认。计划确认后程序仍会检查数据类型、关联基数和资源；工作簿另需WPS与Microsoft Office验收。</p></>}
 </>}</Card>;
}
