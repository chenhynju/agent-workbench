type MenuSeed = {
  id: string;
  parentId: string | null;
  name: string;
  type: 'DIR' | 'MENU' | 'BUTTON';
  orderNum: number;
  path?: string;
  perms?: string;
  icon?: string;
};

export const MENUS: MenuSeed[] = [
  { id: 'dir_dashboard', parentId: null, name: '概览', type: 'DIR', orderNum: 1, path: '/dashboard', icon: 'LayoutDashboard' },
  { id: 'menu_dashboard', parentId: 'dir_dashboard', name: '工作台', type: 'MENU', orderNum: 1, path: '', perms: 'dashboard:view' },

  { id: 'dir_ai', parentId: null, name: '大模型', type: 'DIR', orderNum: 2, path: '/ai', icon: 'Bot' },
  { id: 'menu_playground', parentId: 'dir_ai', name: 'Playground', type: 'MENU', orderNum: 1, path: '/playground', perms: 'playground:use', icon: 'MessagesSquare' },
  { id: 'menu_apikeys', parentId: 'dir_ai', name: 'API Keys', type: 'MENU', orderNum: 2, path: '/api-keys', perms: 'apikey:list', icon: 'KeyRound' },
  { id: 'btn_apikey_manage', parentId: 'menu_apikeys', name: '创建/吊销 Key', type: 'BUTTON', orderNum: 1, perms: 'apikey:manage' },
  { id: 'menu_usage', parentId: 'dir_ai', name: '用量统计', type: 'MENU', orderNum: 3, path: '/usage', perms: 'usage:list', icon: 'BarChart3' },
  { id: 'menu_agents', parentId: 'dir_ai', name: 'Agent 工作流', type: 'MENU', orderNum: 4, path: '/agents', perms: 'agent:read', icon: 'Workflow' },
  { id: 'menu_datasets', parentId: 'dir_ai', name: '数据版本', type: 'MENU', orderNum: 5, path: '/datasets', perms: 'datasets:read', icon: 'BarChart3' },
  { id: 'btn_datasets_manage', parentId: 'menu_datasets', name: '发布数据治理版本', type: 'BUTTON', orderNum: 1, perms: 'datasets:manage' },
  { id: 'menu_experiments', parentId: 'dir_ai', name: '机器学习实验', type: 'MENU', orderNum: 6, path: '/experiments', perms: 'experiments:read', icon: 'FlaskConical' },
  { id: 'btn_experiment_plan', parentId: 'menu_experiments', name: '审阅实验方案', type: 'BUTTON', orderNum: 1, perms: 'experiments:plan' },
  { id: 'btn_experiment_train', parentId: 'menu_experiments', name: '启动及测试实验', type: 'BUTTON', orderNum: 2, perms: 'experiments:train' },
  { id: 'btn_experiment_manage', parentId: 'menu_experiments', name: '取消实验', type: 'BUTTON', orderNum: 3, perms: 'experiments:manage' },
  { id: 'btn_agent_observe', parentId: 'menu_agents', name: '告警与集中日志', type: 'BUTTON', orderNum: 4, perms: 'agent:observe' },
  { id: 'btn_agent_create', parentId: 'menu_agents', name: '创建 Agent 任务', type: 'BUTTON', orderNum: 1, perms: 'agent:create' },
  { id: 'btn_agent_manage', parentId: 'menu_agents', name: '取消/重试任务', type: 'BUTTON', orderNum: 2, perms: 'agent:manage' },
  { id: 'btn_agent_approve', parentId: 'menu_agents', name: '审核 Agent 报告', type: 'BUTTON', orderNum: 3, perms: 'agent:approve' },

  { id: 'dir_org', parentId: null, name: '组织管理', type: 'DIR', orderNum: 3, path: '/org', icon: 'Users' },
  { id: 'btn_org_edit', parentId: 'dir_org', name: '修改组织名称', type: 'BUTTON', orderNum: 5, perms: 'org:edit' },
  { id: 'menu_members', parentId: 'dir_org', name: '成员', type: 'MENU', orderNum: 1, path: '/members', perms: 'member:list' },
  { id: 'btn_member_role', parentId: 'menu_members', name: '分配角色', type: 'BUTTON', orderNum: 1, perms: 'member:assign-role' },
  { id: 'btn_member_remove', parentId: 'menu_members', name: '停用/移除成员', type: 'BUTTON', orderNum: 2, perms: 'member:remove' },
  { id: 'menu_invitations', parentId: 'dir_org', name: '邀请', type: 'MENU', orderNum: 2, path: '/invitations', perms: 'invite:list' },
  { id: 'btn_invite_send', parentId: 'menu_invitations', name: '发起邀请', type: 'BUTTON', orderNum: 1, perms: 'invite:send' },
  { id: 'btn_invite_revoke', parentId: 'menu_invitations', name: '撤销邀请', type: 'BUTTON', orderNum: 2, perms: 'invite:revoke' },
  { id: 'menu_roles', parentId: 'dir_org', name: '角色', type: 'MENU', orderNum: 3, path: '/roles', perms: 'role:list' },
  { id: 'btn_role_add', parentId: 'menu_roles', name: '角色新增', type: 'BUTTON', orderNum: 1, perms: 'role:add' },
  { id: 'btn_role_edit', parentId: 'menu_roles', name: '角色编辑', type: 'BUTTON', orderNum: 2, perms: 'role:edit' },
  { id: 'btn_role_remove', parentId: 'menu_roles', name: '角色删除', type: 'BUTTON', orderNum: 3, perms: 'role:remove' },
  { id: 'btn_role_assign', parentId: 'menu_roles', name: '角色授权', type: 'BUTTON', orderNum: 4, perms: 'role:assign-menu' },

  { id: 'dir_system', parentId: null, name: '系统', type: 'DIR', orderNum: 4, path: '/system', icon: 'Settings' },
  { id: 'menu_audit', parentId: 'dir_system', name: '审计日志', type: 'MENU', orderNum: 1, path: '/audit', perms: 'audit:list', icon: 'ScrollText' },
];

// ==================== 模板角色 ====================
const ALL_MENU_IDS = MENUS.map((m) => m.id);

type RoleSeed = {
  key: string;
  name: string;
  sort: number;
  dataScope: 'ALL' | 'SELF';
  menuIds: string[];
  remark: string;
};

export const ROLES: RoleSeed[] = [
  {
    key: 'OWNER',
    name: '组织拥有者',
    sort: 1,
    dataScope: 'ALL',
    menuIds: ALL_MENU_IDS,
    remark: '不可删除的保留角色，拥有全部权限',
  },
  {
    key: 'ADMIN',
    name: '组织管理员',
    sort: 2,
    dataScope: 'ALL',
    menuIds: ALL_MENU_IDS,
    remark: '受托管理 Key、成员与模型用量',
  },
  {
    key: 'MEMBER',
    name: '普通成员',
    sort: 3,
    dataScope: 'SELF',
    menuIds: [
      'dir_dashboard', 'menu_dashboard',
      'dir_ai', 'menu_playground', 'menu_apikeys', 'btn_apikey_manage', 'menu_usage',
      'menu_agents', 'btn_agent_create', 'btn_agent_manage',
      'menu_datasets',
    ],
    remark: '可使用 Playground、管理自己创建的 Key、查看用量',
  },
  {
    key: 'GUEST',
    name: '访客',
    sort: 4,
    dataScope: 'SELF',
    menuIds: [
      'dir_dashboard', 'menu_dashboard',
      'dir_ai', 'menu_playground',
    ],
    remark: '仅可体验 Playground',
  },
  {
    key: 'REVIEWER', name: 'Agent 审批者', sort: 5, dataScope: 'ALL',
    menuIds: ['dir_dashboard', 'menu_dashboard', 'dir_ai', 'menu_agents', 'btn_agent_approve'],
    remark: '查看组织任务、审批其他成员报告；不能创建任务',
  },
];

