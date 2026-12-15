import type { IconName } from '../components/common/Icon'

export interface PrimaryNavItem {
  to: string
  label: string
  icon: IconName
  exact?: boolean
}

export const PRIMARY_NAV: PrimaryNavItem[] = [
  { to: '/', label: '工作台', icon: 'home', exact: true },
  { to: '/inbox', label: '收件箱', icon: 'inbox' },
  { to: '/tasks', label: '任务', icon: 'tasks' },
  { to: '/team', label: '智能体', icon: 'bot' },
  { to: '/usage', label: '用量', icon: 'chart' },
]

export interface AdvancedNavItem {
  to: string
  label: string
  description: string
  icon: IconName
}

export interface AdvancedNavGroup {
  title: string
  items: AdvancedNavItem[]
}

export const ADVANCED_NAV_GROUPS: AdvancedNavGroup[] = [
  {
    title: '规划与交付',
    items: [
      {
        to: '/projects',
        label: '项目',
        description: '按工作区组织仓库、需求与交付记录',
        icon: 'layers',
      },
      {
        to: '/requirements',
        label: '需求',
        description: '查看由任务生成的需求与当前状态',
        icon: 'book',
      },
      {
        to: '/context',
        label: '代码上下文',
        description: '扫描仓库并维护供 AI 使用的代码上下文',
        icon: 'database',
      },
      {
        to: '/plans',
        label: '执行计划',
        description: '审阅任务拆解、风险判断与验收条件',
        icon: 'workflow',
      },
      {
        to: '/decisions',
        label: '审批',
        description: '处理需要人工确认的高风险操作',
        icon: 'shield',
      },
      {
        to: '/orchestrations',
        label: '智能体编排',
        description: '查看多智能体执行队列与事件',
        icon: 'users',
      },
      {
        to: '/workflows',
        label: '工作流',
        description: '定义、启动并推进流程节点',
        icon: 'workflow',
      },
    ],
  },
  {
    title: '智能体能力',
    items: [
      {
        to: '/agents',
        label: '智能体',
        description: '管理角色模板、实例与运行配置',
        icon: 'users',
      },
      {
        to: '/skills',
        label: '技能',
        description: '管理可复用的提示与能力包',
        icon: 'wand',
      },
    ],
  },
  {
    title: '运行与集成',
    items: [
      {
        to: '/tasks/technical',
        label: '任务技术视图',
        description: '表格筛选、任务抽屉、重试与产物查看',
        icon: 'terminal',
      },
      {
        to: '/integrations',
        label: '集成与沙箱',
        description: '查看补丁整合、运行沙箱与交付结果',
        icon: 'plug',
      },
      {
        to: '/fleet',
        label: '仓库策略',
        description: '查看仓库级开关、成本与熔断策略',
        icon: 'activity',
      },
      {
        to: '/queue',
        label: '队列',
        description: '检查排队、失败与积压任务',
        icon: 'inbox',
      },
      {
        to: '/monitoring',
        label: '运行监控',
        description: '查看 Worker、Webhook 与心跳状态',
        icon: 'chart',
      },
    ],
  },
  {
    title: '验证中心',
    items: [
      {
        to: '/validation',
        label: '验证概览',
        description: '查看测试通过率与最近运行',
        icon: 'check-circle',
      },
      {
        to: '/validation/suites',
        label: '测试套件',
        description: '管理测试套件与执行入口',
        icon: 'layers',
      },
      {
        to: '/validation/cases',
        label: '测试用例',
        description: '浏览用例、历史与断言详情',
        icon: 'tasks',
      },
      {
        to: '/validation/runs',
        label: '测试运行',
        description: '查看实时日志、证据与结果',
        icon: 'play',
      },
    ],
  },
  {
    title: '分析与治理',
    items: [
      {
        to: '/dashboard',
        label: '原仪表盘',
        description: '健康、队列、Worker 与成本总览',
        icon: 'chart',
      },
      {
        to: '/audit',
        label: '审计日志',
        description: '追踪平台操作、调用链与关联 ID',
        icon: 'shield',
      },
      {
        to: '/costs',
        label: '成本',
        description: '按模型、仓库和模式查看模型用量',
        icon: 'database',
      },
    ],
  },
  {
    title: '账户',
    items: [
      {
        to: '/onboarding',
        label: '重新引导',
        description: '重新连接仓库并检查 AI 配置',
        icon: 'sparkles',
      },
    ],
  },
]

export const ADVANCED_PATHS = new Set(
  ADVANCED_NAV_GROUPS.flatMap((group) => group.items.map((item) => item.to)),
)
