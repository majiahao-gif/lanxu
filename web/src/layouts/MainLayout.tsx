import { Avatar, Badge, Button, Drawer, Dropdown, Input, Layout, Menu, message } from 'antd'
import {
  AppstoreOutlined,
  BellOutlined,
  BookOutlined,
  CommentOutlined,
  ClockCircleOutlined,
  DeploymentUnitOutlined,
  HddOutlined,
  HistoryOutlined,
  FileSearchOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  MoreOutlined,
  PictureOutlined,
  PlusOutlined,
  RobotOutlined,
  SearchOutlined,
  SettingOutlined,
  ShareAltOutlined,
  StarOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  ToolOutlined,
  UserOutlined,
  UsergroupAddOutlined,
} from '@ant-design/icons'
import { useEffect, useState } from 'react'
import './workspace.css'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/authStore'
import { useChatHeaderStore } from '@/stores/chatHeaderStore'
import { useGroupHeaderStore } from '@/stores/groupHeaderStore'
import { agentTaskApi } from '@/api/agentTask'
import { AuthenticatedImage } from '@/components/AuthenticatedImage'
const logo = '/lantrace.svg'

const { Sider, Content, Header } = Layout

// 分组导航：按职责归类，分组标题灰色小字，更清晰
const menuItems = [
  {
    type: 'group' as const,
    label: '',
    children: [
      { key: '/life', icon: <AppstoreOutlined />, label: '工作台' },
      { key: '/chat', icon: <CommentOutlined />, label: '对话' },
      { key: '/search', icon: <SearchOutlined />, label: '搜索' },
      { key: '/knowledge', icon: <BookOutlined />, label: '知识库' },
      { key: '/research', icon: <FileSearchOutlined />, label: '深度研究' },
    ],
  },
  {
    type: 'group' as const,
    label: '',
    children: [
      { key: '/memory', icon: <HddOutlined />, label: '记忆' },
      { key: '/graph', icon: <DeploymentUnitOutlined />, label: '知识图谱' },
      { key: '/traces', icon: <HistoryOutlined />, label: '执行轨迹' },
    ],
  },
  {
    type: 'group' as const,
    label: '更多',
    children: [
      { key: '/overview', icon: <AppstoreOutlined />, label: '仪表盘' },
      { key: '/group-chat', icon: <TeamOutlined />, label: '群聊' },
      { key: '/agent-tasks', icon: <ClockCircleOutlined />, label: '定时任务' },
      { key: '/images', icon: <PictureOutlined />, label: '图片库' },
      { key: '/favorites', icon: <StarOutlined />, label: '收藏夹' },
    ],
  },
  {
    type: 'group' as const,
    label: '设置',
    children: [
      { key: '/settings/models', icon: <SettingOutlined />, label: '模型配置' },
      { key: '/settings/agent', icon: <RobotOutlined />, label: '角色配置' },
      { key: '/settings/skills', icon: <ThunderboltOutlined />, label: '技能' },
      { key: '/settings/tools', icon: <ToolOutlined />, label: '工具配置' },
      { key: '/settings/notify', icon: <BellOutlined />, label: '消息推送' },
    ],
  },
]

// 小屏（手机/窄平板）检测：≤768px 走抽屉式侧边栏
function useIsMobile() {
  const [isMobile, setIsMobile] = useState(
    () => typeof window !== 'undefined' && window.innerWidth <= 768,
  )
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 768px)')
    const handler = (e: MediaQueryListEvent) => setIsMobile(e.matches)
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }, [])
  return isMobile
}

export default function MainLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const user = useAuthStore((s) => s.user)
  const logout = useAuthStore((s) => s.logout)
  const isMobile = useIsMobile()
  const lookup = location.pathname === '/search'
  const selectedPath = location.pathname.startsWith('/knowledge-bases/')
    ? '/knowledge'
    : location.pathname
  // 聊天页注册的顶栏操作（手机端聊天页用它替代搜索框，合并成一行）
  const chatHeaderActive = useChatHeaderStore((s) => s.active)
  const chatOpenHistory = useChatHeaderStore((s) => s.openHistory)
  const chatNewChat = useChatHeaderStore((s) => s.newChat)
  const chatOpenShare = useChatHeaderStore((s) => s.openShare)
  const chatCanShare = useChatHeaderStore((s) => s.canShare)
  const showChatHeader = isMobile && chatHeaderActive && location.pathname === '/chat'

  // 群聊页注册的顶栏操作（手机端群聊页用它替代搜索框 + 替代群聊自己的标题栏）
  const groupHeaderActive = useGroupHeaderStore((s) => s.active)
  const groupTitle = useGroupHeaderStore((s) => s.title)
  const groupOpenList = useGroupHeaderStore((s) => s.openList)
  const groupOpenInvite = useGroupHeaderStore((s) => s.openInvite)
  const groupOpenShare = useGroupHeaderStore((s) => s.openShare)
  const groupCanShare = useGroupHeaderStore((s) => s.canShare)
  const groupMoreItems = useGroupHeaderStore((s) => s.moreItems)
  const showGroupHeader = isMobile && groupHeaderActive && location.pathname === '/group-chat'

  // 桌面端：侧边栏折叠（窄条）；移动端：抽屉开关
  const [collapsed, setCollapsed] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)

  // 切换路由后自动关闭移动端抽屉
  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  // 定时任务未读红点：轮询 + 路由切换时刷新（离开任务页 mark-seen 后归零）
  const [unreadTasks, setUnreadTasks] = useState(0)
  useEffect(() => {
    let alive = true
    const fetchUnread = () => {
      agentTaskApi
        .unreadCount()
        .then(({ data }) => {
          if (alive) setUnreadTasks(data.count)
        })
        .catch(() => {})
    }
    fetchUnread()
    const timer = window.setInterval(fetchUnread, 60000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [location.pathname])

  // 主壳挂载时锁死 html/body 滚动（比 :has 更稳），卸载后恢复登录/分享页整页滚动
  useEffect(() => {
    const root = document.documentElement
    root.classList.add('app-shell-active')
    return () => root.classList.remove('app-shell-active')
  }, [])

  const onLogout = async () => {
    await logout()
    message.success('已退出登录')
    navigate('/login', { replace: true })
  }

  // logo 头部（桌面 Sider 与移动抽屉共用）
  const brand = (mini: boolean) => (
    <Link to="/life" aria-label="澜序工作台" className={'lt-brand' + (mini ? ' mini' : '')}>
      <img src={logo} alt="" />
      {!mini && (
        <span>
          澜序<small>Lantrace</small>
        </span>
      )}
    </Link>
  )

  const navMenu = (mini: boolean) => {
    // 给「定时任务」注入未读红点（不改全局静态 menuItems）
    const items = menuItems.map((group) =>
      'children' in group
        ? {
            ...group,
            children: group.children.map((it) =>
              it.key === '/agent-tasks' && unreadTasks > 0 && !mini
                ? {
                    ...it,
                    label: (
                      <Badge count={unreadTasks} size="small" offset={[10, 0]}>
                        <span>{it.label}</span>
                      </Badge>
                    ),
                  }
                : it,
            ),
          }
        : group,
    )
    return (
      <Menu
        mode="inline"
        theme={'light'}
        inlineCollapsed={mini}
        selectedKeys={[selectedPath]}
        items={items}
        onClick={({ key }) => {
          setDrawerOpen(false)
          navigate(key)
        }}
        style={{ borderInlineEnd: 'none', background: 'transparent' }}
      />
    )
  }

  return (
    <Layout style={{ height: '100%', overflow: 'hidden' }} className="app-shell">
      {/* 桌面端：常驻可折叠侧边栏 */}
      {!isMobile && (
        <Sider
          width={216}
          collapsible
          collapsed={collapsed}
          trigger={null}
          collapsedWidth={72}
          style={{
            borderInlineEnd: '1px solid #f0f0f0',
            background: undefined,
            transition: 'background 0.4s',
          }}
        >
          {brand(collapsed)}
          <div className="app-shell-sider-menu" style={{ paddingBottom: 12 }}>
            {navMenu(collapsed)}
          </div>
        </Sider>
      )}

      {/* 移动端：抽屉式侧边栏 */}
      {isMobile && (
        <Drawer
          placement="left"
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          width={216}
          closable={false}
          styles={{
            body: { padding: 0, display: 'flex', flexDirection: 'column', height: '100%' },
            content: undefined,
          }}
        >
          {brand(false)}
          <div className="app-shell-sider-menu" style={{ paddingBottom: 12 }}>
            {navMenu(false)}
          </div>
        </Drawer>
      )}

      <Layout
        className="app-shell-main"
        style={{
          transition: 'background 0.4s',
        }}
      >
        <Header
          style={{
            flexShrink: 0,
            paddingInline: isMobile ? 12 : 24,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            borderBottom: '1px solid #f0f0f0',
            transition: 'background 0.4s',
          }}
        >
          <div style={{ flexShrink: 0, display: 'flex', alignItems: 'center' }}>
            <Button
              type="text"
              aria-label="菜单"
              icon={
                isMobile ? (
                  <MenuUnfoldOutlined />
                ) : collapsed ? (
                  <MenuUnfoldOutlined />
                ) : (
                  <MenuFoldOutlined />
                )
              }
              onClick={() => (isMobile ? setDrawerOpen(true) : setCollapsed((c) => !c))}
              style={{ color: undefined, fontSize: 18 }}
            />
          </div>

          {/* 中间区：手机端聊天页显示「会话 / 新对话」，群聊页显示群控制，其余页面显示搜索框 */}
          {lookup ? (
            <div className="lt-crumb">
              {isMobile ? (
                <>
                  <img src={logo} alt="" />
                  <b>澜序 Lantrace</b>
                </>
              ) : (
                <>
                  工作空间 <span>/</span> <b>搜索</b>
                </>
              )}
            </div>
          ) : showChatHeader ? (
            <div
              style={{
                flex: 1,
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: 8,
                minWidth: 0,
                padding: '0 8px',
              }}
            >
              <Button type="text" icon={<HistoryOutlined />} onClick={() => chatOpenHistory?.()}>
                会话
              </Button>
              <Button type="text" icon={<PlusOutlined />} onClick={() => chatNewChat?.()}>
                新对话
              </Button>
              {chatCanShare && (
                <Button type="text" icon={<ShareAltOutlined />} onClick={() => chatOpenShare?.()}>
                  分享
                </Button>
              )}
            </div>
          ) : showGroupHeader ? (
            <div
              style={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                gap: 4,
                minWidth: 0,
                padding: '0 4px',
              }}
            >
              <Button
                type="text"
                aria-label="群聊列表"
                icon={<TeamOutlined />}
                onClick={() => groupOpenList?.()}
                style={{ flexShrink: 0 }}
              />
              <span
                style={{
                  flex: 1,
                  minWidth: 0,
                  fontWeight: 600,
                  fontSize: 15,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {groupTitle || '群聊'}
              </span>
              <Button
                type="text"
                aria-label="邀请成员"
                icon={<UsergroupAddOutlined />}
                onClick={() => groupOpenInvite?.()}
                style={{ flexShrink: 0 }}
              />
              {groupCanShare && (
                <Button
                  type="text"
                  aria-label="分享群聊"
                  icon={<ShareAltOutlined />}
                  onClick={() => groupOpenShare?.()}
                  style={{ flexShrink: 0 }}
                />
              )}
              {groupMoreItems && groupMoreItems.length > 0 && (
                <Dropdown trigger={['click']} menu={{ items: groupMoreItems }}>
                  <Button
                    type="text"
                    aria-label="更多群聊操作"
                    icon={<MoreOutlined />}
                    style={{ flexShrink: 0 }}
                  />
                </Dropdown>
              )}
            </div>
          ) : (
            <div
              style={{
                flex: 1,
                display: 'flex',
                justifyContent: 'center',
                minWidth: 0,
                padding: isMobile ? '0 8px' : '0 16px',
              }}
            >
              <Input
                className="top-search"
                prefix={<SearchOutlined style={{ color: '#98A2B3' }} />}
                placeholder={isMobile ? '搜索…' : '搜索文档、图片、记忆…'}
                allowClear
                style={{ width: '100%', maxWidth: 560 }}
                onPressEnter={(e) => {
                  const q = (e.target as HTMLInputElement).value.trim()
                  if (q && !e.nativeEvent.isComposing) navigate(`/search?q=${encodeURIComponent(q)}`)
                }}
              />
            </div>
          )}

          <Dropdown
            trigger={['click']}
            menu={{
              items: [
                {
                  key: 'profile',
                  icon: <UserOutlined />,
                  label: '个人中心',
                  onClick: () => navigate('/profile'),
                },
                { type: 'divider' },
                {
                  key: 'logout',
                  icon: <LogoutOutlined />,
                  label: '退出登录',
                  onClick: onLogout,
                },
              ],
            }}
          >
            <button className="lt-user" aria-label="账号菜单">
              {user?.avatar ? (
                <AuthenticatedImage
                  src={user.avatar}
                  alt="头像"
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: '50%',
                    objectFit: 'cover',
                    display: 'block',
                  }}
                />
              ) : (
                <Avatar size={30} style={{ background: '#46716f' }}>
                  {user?.username?.[0]?.toUpperCase() ?? <UserOutlined />}
                </Avatar>
              )}
              {!isMobile && (
                <span style={{ fontWeight: 500, color: undefined }}>
                  {user?.nickname || user?.username || '用户'}
                </span>
              )}
            </button>
          </Dropdown>
        </Header>
        <Content
          className={lookup ? 'app-shell-content lt-lookup' : 'app-shell-content'}
          style={{
            padding: lookup ? undefined : isMobile ? 14 : 24,
          }}
        >
          <Outlet />
        </Content>
        {isMobile && ['/life', '/knowledge', '/search', '/memory'].includes(selectedPath) && (
          <nav className="lt-tabs" aria-label="常用页面">
            {menuItems[0].children.slice(0, 4).map((item) => (
              <Link
                key={item.key}
                to={item.key}
                aria-current={selectedPath === item.key ? 'page' : undefined}
              >
                {item.icon}
                {item.label}
              </Link>
            ))}
          </nav>
        )}
      </Layout>
    </Layout>
  )
}
