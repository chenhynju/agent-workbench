import Workbench from '@/components/workbench/Workbench';
export default function Page({ searchParams }: { searchParams: { run_id?: string } }) {
  const runId = searchParams.run_id && /^[a-f0-9-]{36}$/i.test(searchParams.run_id) ? searchParams.run_id : '';
  return <Workbench initialKind="analysis" initialTaskId={runId} />;
}
