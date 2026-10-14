'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/auth';
import {
  LayoutDashboard, Users, UserCog, MessagesSquare, KeyRound,
  ScrollText, LogOut, Bot, BarChart3, Workflow,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** 不填表示登录即可见（无组织权限要求） */
  perm?: string;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const GROUPS: NavGroup[] = [
  {
    label: '',
    items: [
      { href: '/dashboard', label: '概览', icon: LayoutDashboard, perm: 'dashboard:view' },
    ],
  },
  {
    label: 'AI 工作台',
    items: [
      { href: '/workbench', label: '交付工作台', icon: Workflow, perm: 'agent:read' },
      { href: '/office', label: '办公与资料', icon: ScrollText, perm: 'agent:read' },
      { href: '/analytics', label: '数据分析', icon: BarChart3, perm: 'agent:read' },
      { href: '/datasets', label: '数据版本', icon: BarChart3, perm: 'datasets:read' },
      { href: '/experiments', label: '机器学习实验', icon: Workflow, perm: 'experiments:read' },
      { href: '/calendar', label: '日历与会议', icon: Users, perm: 'agent:read' },
      { href: '/playground', label: 'Playground', icon: MessagesSquare, perm: 'playground:use' },
      { href: '/agents', label: 'Agent 工作流', icon: Workflow, perm: 'agent:read' },
      { href: '/api-keys', label: 'API Keys', icon: KeyRound, perm: 'apikey:list' },
      { href: '/usage', label: '用量与配额', icon: BarChart3, perm: 'usage:list' },
    ],
  },
  {
    label: '组织管理',
    items: [
      { href: '/members', label: '成员', icon: Users, perm: 'member:list' },
      { href: '/invitations', label: '邀请', icon: UserCog, perm: 'invite:list' },
      { href: '/roles', label: '角色权限', icon: UserCog, perm: 'role:list' },
    ],
  },
  {
    label: '系统',
    items: [
      { href: '/audit', label: '审计日志', icon: ScrollText, perm: 'audit:list' },
    ],
  },
];

export default function Sidebar() {
  const [playgroundReady,setPlaygroundReady]=useState(false);
  useEffect(()=>{let active=true;api.get<{configured:boolean;models:unknown[]}[]>('/providers').then(r=>{if(active)setPlaygroundReady(r.data.some(p=>p.configured&&p.models.length>0));}).catch(()=>{});return()=>{active=false;};},[]);
  const pathname = usePathname();
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const organizations = useAuthStore((s) => s.organizations);
  const currentOrgId = useAuthStore((s) => s.currentOrgId);
  const setCurrentOrg = useAuthStore((s) => s.setCurrentOrg);
  const logout = useAuthStore((s) => s.logout);
  const hasPerm = useAuthStore((s) => s.hasPerm);

  const switchOrg = async (id: string) => {
    await setCurrentOrg(id);
    router.refresh();
  };

  return (
    <aside className="w-64 bg-slate-900 text-slate-100 min-h-screen flex flex-col shrink-0">
      <div className="p-4 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <Bot className="w-6 h-6 text-emerald-400" />
          <span className="font-bold text-lg">Agent Workbench</span>
        </div>
      </div>

      {/* 组织切换 */}
      <div className="p-3 border-b border-slate-800">
        <select
          value={currentOrgId || ''}
          onChange={(e) => switchOrg(e.target.value)}
          className="w-full bg-slate-800 text-white text-sm rounded px-2 py-1.5 border border-slate-700"
        >
          {organizations.map((o) => (
            <option key={o.id} value={o.id}>{o.name}</option>
          ))}
        </select>
      </div>

      <nav className="flex-1 px-2 py-3 space-y-4 overflow-y-auto">
        {GROUPS.map((group, gi) => {
          const items = group.items.filter((item) => (!item.perm || hasPerm(item.perm))&&item.href!=='/api-keys'&&(item.href!=='/playground'||playgroundReady));
          if (!items.length) return null;
          return (
            <div key={gi} className="space-y-0.5">
              {group.label && (
                <p className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  {group.label}
                </p>
              )}
              {items.map((item) => {
                const active = pathname === item.href;
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`flex items-center gap-3 px-3 py-1.5 rounded-lg text-sm transition-colors ${
                      active
                        ? 'bg-emerald-600 text-white'
                        : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    {item.label}
                  </Link>
                );
              })}
            </div>
          );
        })}
      </nav>

      <div className="p-3 border-t border-slate-800">
        <div className="text-sm text-slate-200 mb-1 truncate">{user?.name}</div>
        <div className="text-xs text-slate-500 mb-2 truncate">{user?.email}</div>
        <button
          onClick={async () => {
            await logout();
            router.push('/login');
          }}
          className="flex items-center gap-2 text-sm text-slate-400 hover:text-white"
        >
          <LogOut className="w-4 h-4" /> 退出登录
        </button>
      </div>
    </aside>
  );
}
