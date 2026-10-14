import Datasets from '@/components/datasets/Datasets';

export default function Page({ searchParams }: { searchParams: { run_id?: string } }) {
  return <Datasets runId={searchParams.run_id || ''} />;
}
