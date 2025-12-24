import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Avatar, ConfigProvider, Dropdown, Layout, Menu, theme } from 'antd'
import type { MenuProps } from 'antd'
import { Route, Routes, Link, useLocation } from 'react-router-dom'
import {
  ApiOutlined,
  BranchesOutlined,
  ExperimentOutlined,
  FileTextOutlined,
  TagsOutlined,
  UnorderedListOutlined,
  UserOutlined
} from '@ant-design/icons'
import { AuthProvider, useAuth } from './auth'
import WelcomePage from './WelcomePage'
import './app.css'

// Lazy-load route components to reduce the initial bundle.
const PipelineList = lazy(() => import('./pages/PipelineList'))
const PipelineForm = lazy(() => import('./pages/PipelineForm'))
const SourceList = lazy(() => import('./pages/SourceList'))
const CategoryList = lazy(() => import('./pages/CategoryList'))
const InfoList = lazy(() => import('./pages/InfoList'))
const AiMetrics = lazy(() => import('./pages/AiMetrics'))
const Evaluators = lazy(() => import('./pages/Evaluators'))
const UnsubscribePage = lazy(() => import('./pages/Unsubscribe'))
const Users = lazy(() => import('./pages/Users'))
const PipelineClassList = lazy(() => import('./pages/PipelineClassList'))

const { Content, Sider } = Layout

type ThemeMode = 'light' | 'dark'

function getInitialTheme(): ThemeMode {
  if (typeof window === 'undefined') return 'light'
  const stored = window.localStorage.getItem('agentduck-theme')
  if (stored === 'light' || stored === 'dark') return stored
  return 'dark'
}

function AppShell({ themeMode, onToggleTheme }: { themeMode: ThemeMode; onToggleTheme: () => void }) {
  const {
    token: { colorBgContainer }
  } = theme.useToken()
  const { pathname } = useLocation()
  const { user, signOut, setLoginVisible, loginVisible } = useAuth()
  const isAdmin = (user?.is_admin || 0) === 1
  const pageFallback = <div style={{ padding: 24, textAlign: 'center' }}>加载中...</div>
  const themeToggleLabel = themeMode === 'light' ? '深色模式' : '浅色模式'
  const isUnsubscribe = pathname.startsWith('/unsubscribe')
  const shouldShowWelcome = !user || loginVisible

  const menuItems: MenuProps['items'] = useMemo(
    () => [
      {
        type: 'group',
        key: 'my-section',
        label: '我的',
        children: [
          {
            key: 'pipelines',
            label: <Link to="/">我的推送</Link>,
            icon: <UnorderedListOutlined />
          }
        ]
      },
      {
        type: 'group',
        key: 'more-section',
        label: '查看',
        children: [
          {
            key: 'infos',
            label: <Link to="/infos">所有资讯</Link>,
            icon: <FileTextOutlined />
          },
          {
            key: 'sources',
            label: <Link to="/sources">所有来源</Link>,
            icon: <BranchesOutlined />
          },
          {
            key: 'evaluators',
            label: <Link to="/evaluators">评估器</Link>,
            icon: <ApiOutlined />
          },
          {
            key: 'ai-metrics',
            label: <Link to="/ai-metrics">AI指标</Link>,
            icon: <ExperimentOutlined />
          }
        ]
      },
      ...(isAdmin
        ? ([
            {
              type: 'group',
              key: 'admin-section',
              label: '管理',
              children: [
                {
                  key: 'pipelines-all',
                  label: <Link to="/pipelines/all">所有推送</Link>,
                  icon: <UnorderedListOutlined />
                },
                {
                  key: 'categories',
                  label: <Link to="/categories">来源类别</Link>,
                  icon: <TagsOutlined />
                },
                {
                  key: 'users',
                  label: <Link to="/users">用户管理</Link>,
                  icon: <UserOutlined />
                },
                {
                  key: 'pipeline-classes',
                  label: <Link to="/pipeline-classes">推送类别</Link>,
                  icon: <TagsOutlined />
                }
              ]
            }
          ] as MenuProps['items'])
        : [])
    ],
    [isAdmin]
  )

  // Public unsubscribe page: allow访问无需登录
  if (isUnsubscribe) {
    return (
      <Layout style={{ minHeight: '100vh' }}>
        <Content style={{ padding: 24, background: colorBgContainer }}>
          <Suspense fallback={pageFallback}>
            <UnsubscribePage />
          </Suspense>
        </Content>
      </Layout>
    )
  }

  // 未登录：进入欢迎页 + 内嵌登录/注册面板
  if (shouldShowWelcome) {
    return <WelcomePage themeMode={themeMode} onToggleTheme={onToggleTheme} />
  }

  let selectedKey = 'pipelines'
  if (pathname.startsWith('/pipelines/all')) {
    selectedKey = 'pipelines-all'
  } else if (pathname.startsWith('/infos')) {
    selectedKey = 'infos'
  } else if (pathname.startsWith('/sources')) {
    selectedKey = 'sources'
  } else if (pathname.startsWith('/categories')) {
    selectedKey = 'categories'
  } else if (pathname.startsWith('/pipeline-classes')) {
    selectedKey = 'pipeline-classes'
  } else if (pathname.startsWith('/ai-metrics')) {
    selectedKey = 'ai-metrics'
  } else if (pathname.startsWith('/evaluators')) {
    selectedKey = 'evaluators'
  } else if (pathname.startsWith('/users')) {
    selectedKey = 'users'
  }

  return (
    <Layout className="app-layout">
      <Sider
        width={260}
        theme="dark"
        className="app-sider"
        breakpoint="lg"
        collapsedWidth={72}
        zeroWidthTriggerStyle={{ top: 16 }}
      >
        <div className="sider-shell">
          <div className="sider-brand">情报鸭 · 控制台</div>
          <div className="sider-menu-scroll">
            <Menu mode="inline" theme="dark" selectedKeys={[selectedKey]} items={menuItems} className="app-menu" />
          </div>
          <div className="sider-footer">
            {user ? (
              <Dropdown
                menu={{
                  items: [
                    { key: 'name', label: <span>您好，{user.name}</span> },
                    {
                      key: 'toggle-theme',
                      label: themeToggleLabel,
                      onClick: () => onToggleTheme()
                    },
                    { type: 'divider' },
                    { key: 'logout', label: '退出登录', onClick: () => signOut() }
                  ]
                }}
              >
                <div className="sider-user">
                  <Avatar size={36}>{user.name?.[0] || 'U'}</Avatar>
                  <div className="sider-user-meta">
                    <div className="sider-name">{user.name}</div>
                    <div className="sider-role">{isAdmin ? '管理员' : '普通用户'}</div>
                  </div>
                </div>
              </Dropdown>
            ) : (
              <a className="sider-login" onClick={() => setLoginVisible(true)}>
                登录/注册
              </a>
            )}
          </div>
        </div>
      </Sider>
      <Layout className="app-main">
        <Content className="app-content" style={{ background: colorBgContainer }}>
          <Suspense fallback={pageFallback}>
            <Routes>
              <Route path="/" element={<PipelineList mode="mine" />} />
              <Route path="/pipelines/all" element={<PipelineList mode="all" />} />
              <Route path="/new" element={<PipelineForm />} />
              <Route path="/edit/:id" element={<PipelineForm />} />
              <Route path="/infos" element={<InfoList />} />
              <Route path="/sources" element={<SourceList />} />
              <Route path="/categories" element={<CategoryList />} />
              <Route path="/pipeline-classes" element={<PipelineClassList />} />
              <Route path="/ai-metrics" element={<AiMetrics />} />
              <Route path="/evaluators" element={<Evaluators />} />
              <Route path="/users" element={<Users />} />
            </Routes>
          </Suspense>
        </Content>
      </Layout>
    </Layout>
  )
}

export default function App() {
  const [themeMode, setThemeMode] = useState<ThemeMode>(getInitialTheme)

  useEffect(() => {
    window.localStorage.setItem('agentduck-theme', themeMode)
    document.body.setAttribute('data-theme-mode', themeMode)
  }, [themeMode])

  const algorithm = useMemo(
    () => (themeMode === 'dark' ? theme.darkAlgorithm : theme.defaultAlgorithm),
    [themeMode]
  )

  const themeTokens = useMemo(
    () =>
      themeMode === 'dark'
        ? {
            // Brighter preset blues so links stay readable on dark surfaces
            colorLink: '#69b1ff', // blue-4
            colorLinkHover: '#91caff', // blue-3
            colorLinkActive: '#4096ff' // blue-5
          }
        : undefined,
    [themeMode]
  )

  return (
    <ConfigProvider theme={{ algorithm, token: themeTokens }}>
      <AuthProvider>
        <AppShell themeMode={themeMode} onToggleTheme={() => setThemeMode((prev) => (prev === 'light' ? 'dark' : 'light'))} />
      </AuthProvider>
    </ConfigProvider>
  )
}
