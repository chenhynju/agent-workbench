import Workbench from '@/components/workbench/Workbench';
export default function Page({searchParams}:{searchParams:{kind?:string}}){const kind=searchParams.kind;const selectedKind=kind==='analysis'||kind==='pdf'||kind==='minutes'||kind==='vba'?kind:'office';return <Workbench key={selectedKind} initialKind={selectedKind}/>;}
