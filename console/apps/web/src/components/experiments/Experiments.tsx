'use client';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';
import { Button, Card, Input, Textarea } from '@/components/ui';

type Field = {name:string;logical_dtype:string;role:string;privacy:string;available_at:string;unit?:string;label_definition?:string};
type Metadata = {dataset_ref:Record<string,string>;dictionary:{columns:Field[]};profile:{row_count:number};local_training:boolean};
type Algorithm = {id:string;label:string;task:string;requires_requalification:boolean};
type Capabilities = {algorithms:Algorithm[];extended_algorithms_ready:boolean};
type Plan = {id:string;payload:string;revision:number;plan_hash:string;status:string};
type Job = {id:string;plan_id:string;status:string;phase:string;reserved_seconds:number;charged_seconds:number|null;error_code:string|null;result?:Record<string,unknown>;events?:{kind:string;detail:string;fencing:number}[]};
type Proposal = {id:string;status:string;error_code?:string;result?:{proposal?:{plan:Record<string,unknown>|null;questions:string[];rationale:string};report?:{summary:string;limitations:string[];evidence:string[]};office?:{files:{name:string}[];office_compatibility:string};review:{accepted:boolean;issues:string[]}};events?:{stage:string;detail:string}[]};
function errorText(error:unknown){const e=error as {response?:{data?:{message?:string;detail?:string}};message?:string};return e.response?.data?.detail||e.response?.data?.message||e.message||'实验操作失败';}

export default function Experiments(){
  const query=useSearchParams(); const org=useAuthStore(s=>s.currentOrgId); const hasPerm=useAuthStore(s=>s.hasPerm);
  const [dataset,setDataset]=useState(query.get('dataset')||'');const [meta,setMeta]=useState<Metadata|null>(null);
  const [goal,setGoal]=useState('');const [sample,setSample]=useState('');const [predictionTime,setPredictionTime]=useState('');
  const [task,setTask]=useState('regression');const [positive,setPositive]=useState('');
  const [capabilities,setCapabilities]=useState<Capabilities|null>(null);
  const [candidates,setCandidates]=useState(['linear','tree','forest']);
  const [predictVersion,setPredictVersion]=useState('');const [algorithm,setAlgorithm]=useState('kmeans');
  const [draft,setDraft]=useState('');const [saved,setSaved]=useState<Plan|null>(null);const [approved,setApproved]=useState(false);
  const [proposal,setProposal]=useState<Proposal|null>(null);
  const [download,setDownload]=useState<{url:string;name:string}|null>(null);const downloadUrls=useRef<string[]>([]);
  const [jobs,setJobs]=useState<Job[]>([]);const [selected,setSelected]=useState<Job|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);
  const [contentScope,setContentScope]=useState(`${org}:${dataset}`);
  const scope=useRef('');scope.current=`${org}:${dataset}`;
  const selectedId=selected?.id;const selectedRef=useRef(selectedId);selectedRef.current=selectedId;
  const request=useRef({body:'',key:''});
  useEffect(()=>{setCapabilities(null);setCandidates(['linear','tree','forest']);setAlgorithm('kmeans');
    if(!org||!hasPerm('experiments:read'))return;
    const abort=new AbortController();
    api.get<Capabilities>('/experiments/capabilities',{signal:abort.signal}).then(r=>{if(!abort.signal.aborted)setCapabilities(r.data);}).catch(()=>{});
    return()=>abort.abort();
  },[org,hasPerm]);
  useEffect(()=>{setContentScope(`${org}:${dataset}`);setMeta(null);setSaved(null);setDraft('');setApproved(false);setJobs([]);setSelected(null);setProposal(null);setDownload(null);setGoal('');setSample('');setPredictionTime('');setPredictVersion('');setError('');setBusy(false);request.current={body:'',key:''};
    downloadUrls.current.forEach(url=>URL.revokeObjectURL(url));downloadUrls.current=[];
    if(!org||!hasPerm('experiments:read')||!dataset)return;
    const captured=`${org}:${dataset}`;const abort=new AbortController();
    api.get<Metadata>(`/experiments/datasets/${dataset}`,{signal:abort.signal}).then(r=>{if(scope.current===captured)setMeta(r.data);}).catch(e=>{if(!abort.signal.aborted&&scope.current===captured)setError(errorText(e));});
    return()=>abort.abort();
  },[org,dataset,hasPerm]);
  const refresh=useCallback(async()=>{if(!org||!hasPerm('experiments:read'))return;const captured=`${org}:${dataset}`;
    const r=await api.get<Job[]>('/experiments/jobs');if(scope.current===captured)setJobs(r.data);
    if(selectedId){try{const detail=await api.get<Job>(`/experiments/jobs/${selectedId}`);if(scope.current===captured&&selectedRef.current===selectedId)setSelected(detail.data);}catch(e){if(scope.current===captured&&selectedRef.current===selectedId){setSelected(null);setDownload(null);}throw e;}}
  },[org,dataset,hasPerm,selectedId]);
  useEffect(()=>{let active=true;const run=()=>{if(!document.hidden)refresh().catch(e=>{if(active)setError(errorText(e));});};run();const timer=setInterval(run,3000);return()=>{active=false;clearInterval(timer);};},[refresh]);
  function generate(){if(!meta)return;const target=meta.dictionary.columns.find(f=>f.role==='target');if(task!=='exploration'&&!target){setError('请先在数据治理中明确目标字段与标签口径。');return;}
    const features=meta.dictionary.columns.filter(f=>f.role==='feature'&&f.available_at==='before_prediction'&&['public','internal'].includes(f.privacy)&&f.logical_dtype!=='datetime').map(f=>({name:f.name,kind:f.logical_dtype==='decimal'?'numeric':'categorical',unit:f.unit||null,available_at:'before_prediction',privacy:f.privacy}));
    const entity=meta.dictionary.columns.find(f=>f.role==='entity');
    const value=task==='exploration'?{schema_version:1,dataset_ref:meta.dataset_ref,goal,task,sample_unit:sample,features,algorithm,components:2,seed:42,budget:{fits:1,wall_seconds:120,memory_mb:512,encoded_features:100},questions:[],resource_profile:'local-cpu-development-v1'}:{schema_version:1,dataset_ref:meta.dataset_ref,goal,task,target:target?.name,target_unit:target?.unit||null,label_definition:target?.label_definition||'',positive_label:task==='binary_classification'?positive:null,sample_unit:sample,prediction_time:predictionTime,features,
      split:{strategy:entity?'group':'random',entity_key:entity?.name||null},candidates:candidates.map(algorithm=>({algorithm})),primary_metric:task==='regression'?'mae':'f1_macro',seed:42,budget:{fits:candidates.length+1,wall_seconds:120,memory_mb:512,encoded_features:1000},questions:[],resource_profile:'local-cpu-development-v1'};
    setDraft(JSON.stringify(value,null,2));setSaved(null);setApproved(false);setError('');
  }
  useEffect(()=>{if(!proposal||!['queued','running'].includes(proposal.status))return;const captured=scope.current;const id=proposal.id;let active=true;
    const timer=setInterval(()=>{api.get<Proposal>(`/experiments/proposals/${id}`).then(r=>{if(active&&scope.current===captured)setProposal(r.data);}).catch(e=>{if(active&&scope.current===captured)setError(errorText(e));});},3000);
    return()=>{active=false;clearInterval(timer);};},[proposal,org,dataset]);
  async function action(work:()=>Promise<void>){const captured=scope.current;setBusy(true);setError('');try{await work();}catch(e){if(scope.current===captured)setError(errorText(e));}finally{if(scope.current===captured)setBusy(false);}}
  async function propose(){const captured=scope.current;const body=JSON.stringify({version_id:dataset,goal});if(request.current.body!==body)request.current={body,key:crypto.randomUUID()};
    const r=await api.post<Proposal>('/experiments/proposals',JSON.parse(body),{headers:{'Idempotency-Key':request.current.key}});if(scope.current===captured)setProposal(r.data);}
  async function downloadFile(path:string,name:string){const captured=scope.current;const r=await api.get<Blob>(path,{responseType:'blob'});if(scope.current===captured){const url=URL.createObjectURL(r.data);downloadUrls.current.push(url);setDownload({url,name});}}
  async function save(){const captured=scope.current;const plan=JSON.parse(draft);const body=JSON.stringify({plan});if(request.current.body!==body)request.current={body,key:crypto.randomUUID()};
    const r=saved?await api.post<Plan>(`/experiments/plans/${saved.id}/revise`,{plan,expected_revision:saved.revision}):await api.post<Plan>('/experiments/plans',{plan},{headers:{'Idempotency-Key':request.current.key}});
    if(scope.current===captured){setSaved(r.data);setDraft(JSON.stringify(JSON.parse(r.data.payload),null,2));setApproved(false);}
  }
  async function confirm(){if(!saved)return;const captured=scope.current;const r=await api.post<Plan>(`/experiments/plans/${saved.id}/confirm`,{expected_revision:saved.revision,plan_hash:saved.plan_hash});if(scope.current===captured){setSaved(r.data);setApproved(false);}}
  async function train(){if(!saved)return;const captured=scope.current;const body=JSON.stringify({plan_id:saved.id,plan_hash:saved.plan_hash});if(request.current.body!==body)request.current={body,key:crypto.randomUUID()};const r=await api.post<Job>('/experiments/jobs',JSON.parse(body),{headers:{'Idempotency-Key':request.current.key}});if(scope.current===captured){setSelected(r.data);await refresh();}}
  if(!hasPerm('experiments:read'))return <p className="p-8">你没有当前组织的实验读取权限。</p>;
  if(contentScope!==scope.current)return <p className="p-8">正在核验当前组织的数据权限…</p>;
  const unchanged=!!saved&&draft===JSON.stringify(JSON.parse(saved.payload),null,2);
  return <div className="mx-auto max-w-6xl space-y-5 p-8"><h1 className="text-2xl font-semibold">机器学习实验</h1><p className="text-sm text-slate-600">先核验数据与业务口径，再确认方案。候选只使用训练与验证数据；冻结后另行执行独立测试。</p>
    <Link href="/datasets" className="text-emerald-700">返回数据版本与治理</Link>{error&&<p role="alert" className="rounded border border-red-200 p-3 text-red-700">{error}</p>}
    <Card className="space-y-3 p-5"><label className="block">数据版本ID<Input aria-label="实验数据版本ID" value={dataset} onChange={e=>setDataset(e.target.value.trim())}/></label>
      {meta&&<><p>{meta.profile.row_count}行 · 字段与用途已核验</p><p>{meta.local_training?'独立本地CPU池已配置':'独立CPU池未合格或未配置，当前不能训练。生产训练关闭。'}</p>
        <label className="block">目标<Textarea aria-label="实验目标" value={goal} onChange={e=>setGoal(e.target.value)}/></label>
        <label className="block">每行代表什么<Input aria-label="样本单位" value={sample} onChange={e=>setSample(e.target.value)}/></label>
        <label className="block">预测发生时点<Input aria-label="预测时点" value={predictionTime} onChange={e=>setPredictionTime(e.target.value)}/></label>
        <label className="block">任务<select aria-label="实验任务类型" value={task} onChange={e=>{setTask(e.target.value);setCandidates(['linear','tree','forest']);}} className="ml-3 rounded border p-2"><option value="regression">回归</option><option value="binary_classification">二分类</option><option value="multiclass_classification">多分类</option><option value="exploration">无标签探索</option></select></label>
        {task==='exploration'&&<label>算法<select aria-label="探索算法" value={algorithm} onChange={e=>setAlgorithm(e.target.value)}>{(capabilities?.algorithms?.filter(a=>a.task==='exploration')||[{id:'kmeans',label:'KMeans分群'},{id:'pca',label:'PCA降维'},{id:'isolation_forest',label:'IsolationForest异常筛查'}]).map(a=><option key={a.id} value={a.id} disabled={'requires_requalification' in a&&a.requires_requalification&&!capabilities?.extended_algorithms_ready}>{a.label}{'requires_requalification' in a&&a.requires_requalification&&!capabilities?.extended_algorithms_ready?'（待验证运行池）':''}</option>)}</select><p>只报告结构指标或异常分数，无标签准确率。DBSCAN、层次和谱聚类只处理本批数据。</p></label>}
        {task!=='exploration'&&capabilities?.algorithms&&<fieldset className="rounded border p-3"><legend>候选算法（最多3个，另含Dummy基线）</legend><div className="grid gap-2 sm:grid-cols-2">{capabilities.algorithms.filter(a=>a.task==='both'||a.task===(task==='regression'?'regression':'classification')).map(a=><label key={a.id} className="text-sm"><input type="checkbox" className="mr-2" checked={candidates.includes(a.id)} disabled={(a.requires_requalification&&!capabilities.extended_algorithms_ready)||(!candidates.includes(a.id)&&candidates.length>=3)||(candidates.includes(a.id)&&candidates.length===1)} onChange={e=>setCandidates(current=>e.target.checked?[...current,a.id]:current.filter(id=>id!==a.id))}/>{a.label}{a.requires_requalification&&!capabilities.extended_algorithms_ready?'（待验证运行池）':''}</label>)}</div></fieldset>}
        {task==='binary_classification'&&<label className="block">正类原值<Input aria-label="正类" value={positive} onChange={e=>setPositive(e.target.value)}/></label>}
        <Button disabled={busy||!goal||!hasPerm('experiments:plan')} onClick={()=>action(propose)}>团队Planner规划与Reviewer审阅</Button>
        <Button disabled={!goal||!sample||(task!=='exploration'&&!predictionTime)||!hasPerm('experiments:plan')} onClick={generate}>生成结构草案（程序工具）</Button><p className="text-xs text-slate-500">程序草案根据已发布字段生成结构。团队规划需要授权字段用途和在线模型；必要业务问题会显示在下方。</p></>}
    </Card>
    {proposal&&<Card className="space-y-3 p-5"><h2 className="font-semibold">团队规划 · {proposal.status}</h2>{proposal.error_code&&<p role="alert">{proposal.error_code}</p>}
      {proposal.result?.proposal&&<><p>{proposal.result.proposal.rationale}</p>{proposal.result.proposal.questions.map((q,i)=><p key={i}>{i+1}. {q}</p>)}
        {proposal.result.proposal.plan&&<Button disabled={!hasPerm('experiments:plan')} onClick={()=>{setDraft(JSON.stringify(proposal.result?.proposal?.plan,null,2));setSaved(null);setApproved(false);}}>载入方案并修订确认</Button>}</>}
      {proposal.result?.report&&<><p>{proposal.result.report.summary}</p>{proposal.result.report.limitations.map((value,i)=><p key={i}>{value}</p>)}<p>审阅：{proposal.result.review.accepted?'通过':'需修订'}</p>{proposal.result.review.issues.map((value,i)=><p key={i}>{value}</p>)}
        <p>Office兼容验收：{proposal.result.office?.office_compatibility}</p>{proposal.status==='ready'&&proposal.result.office?.files.map(file=><Button key={file.name} onClick={()=>action(()=>downloadFile(`/experiments/proposals/${proposal.id}/reports/${file.name}`,file.name))}>下载{file.name}</Button>)}</>}
      {proposal.events?.map((e,i)=><p key={i} className="text-xs">{e.stage} · {e.detail}</p>)}
    </Card>}
    {draft&&<Card className="space-y-3 p-5"><h2 className="font-semibold">审阅与冻结方案</h2><Textarea aria-label="结构化实验方案" rows={18} className="font-mono text-xs" value={draft} onChange={e=>{setDraft(e.target.value);setApproved(false);}}/>
      <Button disabled={busy||!hasPerm('experiments:plan')} onClick={()=>action(save)}>校验并保存方案</Button>
      {saved&&<><p className="break-all text-xs">修订{saved.revision} · {saved.status} · hash {saved.plan_hash}</p><label className="flex gap-2"><input type="checkbox" checked={approved} onChange={e=>setApproved(e.target.checked)}/>我已核对标签、预测时点、特征、划分与预算。</label>
        <Button disabled={busy||!approved||!unchanged||!hasPerm('experiments:plan')} onClick={()=>action(confirm)}>确认当前hash</Button>
        <Button disabled={busy||saved.status!=='confirmed'||!unchanged||!meta?.local_training||!hasPerm('experiments:train')} onClick={()=>action(train)}>预占预算并训练</Button></>}
    </Card>}
    <Card className="space-y-3 p-5"><h2 className="font-semibold">实验任务</h2>{jobs.length===0?<p>尚无实验任务。</p>:jobs.map(job=><button key={job.id} className="block w-full rounded border p-3 text-left" onClick={()=>setSelected(job)}>{job.phase} · {job.status} · 预占{job.reserved_seconds}s / 结算{job.charged_seconds??'待结算'}s · {job.id}</button>)}</Card>
    {selected&&<Card className="space-y-3 p-5"><h2 className="font-semibold">{selected.phase} · {selected.status}</h2>{selected.error_code&&<p role="alert">{selected.error_code}</p>}
      {['queued','running','cancel_requested'].includes(selected.status)&&<Button disabled={busy||!hasPerm('experiments:manage')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Job>(`/experiments/jobs/${selected.id}/cancel`);if(scope.current===captured)setSelected(r.data);})}>请求取消并回收</Button>}
      {selected.phase==='train'&&selected.status==='completed'&&typeof selected.result?.freeze_hash==='string'&&<Button disabled={busy||!hasPerm('experiments:train')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Job>(`/experiments/jobs/${selected.id}/finalize`,{freeze_hash:selected.result?.freeze_hash},{headers:{'Idempotency-Key':crypto.randomUUID()}});if(scope.current===captured)setSelected(r.data);})}>冻结后执行独立test（只执行一次）</Button>}
      {selected.result&&<pre className="overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(selected.result,null,2)}</pre>}
      {selected.status==='completed'&&['train','test','explore','predict','replay'].includes(selected.phase)&&<Button disabled={busy||!hasPerm('experiments:plan')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Proposal>(`/experiments/jobs/${selected.id}/report`,undefined,{headers:{'Idempotency-Key':crypto.randomUUID()}});if(scope.current===captured)setProposal(r.data);})}>ReportWriter解释与Reviewer复核</Button>}
      {selected.status==='completed'&&['train','explore'].includes(selected.phase)&&['reference','complete'].map(mode=><Button key={mode} disabled={busy||!hasPerm('experiments:manage')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Job>(`/experiments/jobs/${selected.id}/archive`,{mode},{headers:{'Idempotency-Key':crypto.randomUUID()}});if(scope.current===captured)setSelected(r.data);})}>{mode==='complete'?'授权完整归档':'生成引用包（列明缺失输入）'}</Button>)}
      {selected.phase==='archive'&&selected.status==='completed'&&<><Button disabled={busy} onClick={()=>action(()=>downloadFile(`/experiments/jobs/${selected.id}/archive`,`${selected.id}.zip`))}>下载实验包</Button><Button disabled={busy||!hasPerm('experiments:train')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Job>(`/experiments/jobs/${selected.id}/replay`,undefined,{headers:{'Idempotency-Key':crypto.randomUUID()}});if(scope.current===captured)setSelected(r.data);})}>从原件在干净锁定环境复跑</Button></>}
      {selected.phase==='train'&&selected.status==='completed'&&<><label>用于批量预测的新数据版本<Input value={predictVersion} onChange={e=>setPredictVersion(e.target.value.trim())}/></label><Button disabled={busy||!predictVersion||!hasPerm('experiments:train')} onClick={()=>action(async()=>{const captured=scope.current;const r=await api.post<Job>(`/experiments/jobs/${selected.id}/predict`,{version_id:predictVersion,freeze_hash:selected.result?.freeze_hash},{headers:{'Idempotency-Key':crypto.randomUUID()}});if(scope.current===captured)setSelected(r.data);})}>核验新版本并批量预测</Button></>}
      {selected.events?.map((e,i)=><p key={i} className="text-xs">{e.kind} · fencing {e.fencing} · {e.detail}</p>)}
    </Card>}
    {download&&<a className="block rounded border p-3 text-emerald-700" href={download.url} download={download.name}>保存已校验文件：{download.name}</a>}
  </div>;
}
