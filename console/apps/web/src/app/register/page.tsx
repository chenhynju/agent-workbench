'use client';
import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';
import Link from 'next/link';
import { useRouter } from 'next/navigation';

const schema = z.object({
  email: z.string().trim().toLowerCase().email('请输入有效邮箱').max(254),
  password: z.string().min(12, '密码至少 12 个字符').max(72, '密码不能超过 72 个字符')
    .refine(value => new TextEncoder().encode(value).length <= 72, '密码的 UTF-8 编码不能超过 72 字节'),
  confirmPassword: z.string(),
  name: z.string().trim().min(1, '请输入姓名或昵称').max(64, '最多 64 个字符'),
  organizationName: z.string().trim().max(64, '最多 64 个字符').optional(),
}).refine(value => value.password === value.confirmPassword, { message: '两次密码不一致', path: ['confirmPassword'] });
type Form = z.infer<typeof schema>;

export default function RegisterPage() {
  const router = useRouter();
  const [error, setError] = useState('');
  const [available, setAvailable] = useState<boolean | null>(null);
  const form = useForm<Form>({ resolver: zodResolver(schema), defaultValues: { name: '', email: '', password: '', confirmPassword: '', organizationName: '' } });
  useEffect(() => {
    let active = true;
    api.get('/auth/oauth/providers').then(({ data }) => { if (active) setAvailable(data.email_signup === true); })
      .catch(() => { if (active) { setAvailable(false); setError('注册服务暂不可用，请稍后重试'); } });
    return () => { active = false; };
  }, []);
  const onSubmit = form.handleSubmit(async ({ confirmPassword: _confirm, ...values }) => {
    setError('');
    try {
      const { data } = await api.post('/auth/register', values);
      if (data?.requireEmailVerification === false && data?.accessToken) {
        useAuthStore.getState().setToken(data.accessToken);
        await useAuthStore.getState().loadProfile();
        router.push('/workbench');
      } else {
        router.push(`/check-email?email=${encodeURIComponent(values.email)}&sent=${data.emailSent === true ? '1' : '0'}`);
      }
    } catch (e: any) {
      const message = e.response?.data?.message;
      setError(Array.isArray(message) ? message.join('；') : message || '注册失败，请稍后重试');
    }
  });
  const fields = [
    ['name', '姓名或昵称', 'text', 'name'], ['email', '邮箱', 'email', 'email'],
    ['password', '密码（至少 12 个字符）', 'password', 'new-password'],
    ['confirmPassword', '确认密码', 'password', 'new-password'], ['organizationName', '工作区名称（可选）', 'text', 'organization'],
  ] as const;
  return <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
    <div className="w-full max-w-md bg-white rounded-2xl shadow-lg p-8">
      <h1 className="text-2xl font-bold text-center mb-2">注册 Agent Workbench</h1>
      <p className="text-center text-slate-500 text-sm mb-6">验证邮箱，创建独立的办公与数据工作区</p>
      {error && <div role="alert" className="bg-red-50 text-red-700 text-sm p-3 rounded mb-4">{error}</div>}
      {available === false && !error && <p role="status" className="text-sm bg-amber-50 p-3 rounded mb-4">邮箱注册暂未开放，请联系管理员。</p>}
      <form onSubmit={onSubmit} className="space-y-4">
        {fields.map(([name, label, type, autoComplete]) => <div key={name}>
          <label htmlFor={`register-${name}`} className="block text-sm font-medium mb-1">{label}</label>
          <input id={`register-${name}`} {...form.register(name)} type={type} autoComplete={autoComplete}
            aria-invalid={!!form.formState.errors[name]} aria-describedby={form.formState.errors[name] ? `error-${name}` : undefined}
            maxLength={name === 'email' ? 254 : name === 'password' || name === 'confirmPassword' ? 72 : 64}
            className="w-full border rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500" />
          {form.formState.errors[name] && <p id={`error-${name}`} className="mt-1 text-xs text-red-600">{form.formState.errors[name]?.message}</p>}
        </div>)}
        <p className="text-xs text-slate-500 leading-5">注册后先验证邮箱再登录。新工作区有每月 100,000 Token 的对话试用额度；办公任务还有独立预算与权限限制。</p>
        <button type="submit" disabled={form.formState.isSubmitting || available !== true} className="w-full bg-emerald-700 text-white py-2 rounded-lg hover:bg-emerald-800 disabled:opacity-50">
          {form.formState.isSubmitting ? '正在创建账号…' : available === null ? '正在检查注册服务…' : '注册并发送验证邮件'}
        </button>
      </form>
      <p className="text-center text-sm text-slate-500 mt-4">已有账号？<Link href="/login" className="text-emerald-700 underline">返回登录</Link></p>
    </div>
  </main>;
}
