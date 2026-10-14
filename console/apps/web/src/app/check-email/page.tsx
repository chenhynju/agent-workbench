'use client';
import { Suspense, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';

function CheckEmailInner() {
  const params = useSearchParams();
  const email = params.get('email') ?? '';
  const sent = params.get('sent') === '1';
  const [notice, setNotice] = useState('');
  const [resending, setResending] = useState(false);

  const resend = async () => {
    setResending(true);
    setNotice('');
    try {
      const { data } = await api.post('/auth/resend-verification', { email });
      setNotice(data.emailSent === false ? '邮件暂未送出，请稍后再试。账号已保留。' : '如果该邮箱尚未验证，我们已提交验证邮件，请检查收件箱和垃圾邮件。');
    } catch (e: any) {
      setNotice(e.response?.data?.message || '发送失败，请稍后再试');
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-lg p-8 text-center">
        <div className="mx-auto mb-4 w-12 h-12 rounded-full bg-blue-50 flex items-center justify-center text-2xl">
          ✉️
        </div>
        <h1 className="text-xl font-bold mb-2">请验证你的邮箱</h1>
        <p className="text-slate-500 text-sm leading-6 mb-1">
          {sent ? '验证邮件已提交发送，请查收' : '请查收验证邮件；若尚未收到，可重新发送'}
        </p>
        <p className="text-slate-900 font-medium text-sm mb-6">{email}</p>
        <p className="text-slate-500 text-xs leading-6 mb-6">
          请在 24 小时内点击邮件中的链接完成注册。若未收到，请检查垃圾邮件或点击下方按钮重新发送。
        </p>

        {notice && (
          <div className="bg-blue-50 text-blue-700 text-xs p-3 rounded mb-4">{notice}</div>
        )}

        <button
          onClick={resend}
          disabled={resending || !email}
          className="w-full bg-blue-600 text-white py-2 rounded-lg hover:bg-blue-700 disabled:opacity-50 text-sm"
        >
          {resending ? '发送中...' : '重新发送验证邮件'}
        </button>

        <p className="text-sm text-slate-500 mt-4">
          <Link href="/login" className="text-blue-600">返回登录</Link>
        </p>
      </div>
    </div>
  );
}

export default function CheckEmailPage() {
  return (
    <Suspense>
      <CheckEmailInner />
    </Suspense>
  );
}
