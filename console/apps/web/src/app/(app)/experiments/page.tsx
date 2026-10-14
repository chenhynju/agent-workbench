import { Suspense } from 'react';
import Experiments from '@/components/experiments/Experiments';
export default function Page(){return <Suspense fallback={<p className="p-8">正在加载实验…</p>}><Experiments/></Suspense>;}
