import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRightOutlined,
  BulbOutlined,
  ExperimentOutlined,
  MailOutlined,
  MoonOutlined,
  SunOutlined,
  ThunderboltOutlined
} from '@ant-design/icons'
import { Button, Form, Input, Tabs, Tag, message } from 'antd'
import { requestLoginCode, requestSignupCode, verifyLogin, verifySignup } from './api'
import { useAuth } from './auth'
import './welcome.css'

type TabKey = 'login' | 'signup'
type ThemeMode = 'light' | 'dark'

const heroShots = [
  '/landing/PixPin_2025-12-04_19-33-19.png',
  '/landing/PixPin_2025-12-04_19-16-01.png',
  '/landing/PixPin_2025-12-04_19-16-19.png'
]

export default function WelcomePage({ themeMode, onToggleTheme }: { themeMode: ThemeMode; onToggleTheme: () => void }) {
  const { loginVisible, setLoginVisible, setUser } = useAuth()
  const [tab, setTab] = useState<TabKey>('login')
  const [codeSent, setCodeSent] = useState(false)
  const [loading, setLoading] = useState(false)
  const [panelOpen, setPanelOpen] = useState(false)
  const [previewSrc, setPreviewSrc] = useState<string | null>(null)
  const [form] = Form.useForm()
  const authRef = useRef<HTMLDivElement | null>(null)
  const themeToggleLabel = themeMode === 'dark' ? '浅色模式' : '深色模式'
  const themeToggleIcon = themeMode === 'dark' ? <SunOutlined /> : <MoonOutlined />

  // 登录请求失败或手动触发时，打开面板
  useEffect(() => {
    if (loginVisible) setPanelOpen(true)
  }, [loginVisible])

  // 收起时恢复初始表单状态
  useEffect(() => {
    if (!panelOpen) {
      form.resetFields()
      setTab('login')
      setCodeSent(false)
    }
  }, [panelOpen, form])

  const handleStart = () => {
    setPanelOpen(true)
    // 不必强制切换 loginVisible，这样避免整体重渲染带来的闪烁
    if (!loginVisible) setLoginVisible(true)
  }

  const handleMissingEmail = (email: string) => {
    setTab('signup')
    setCodeSent(false)
    form.setFieldsValue({ email })
    message.error('邮箱未注册，已自动切换到注册模式')
  }

  useEffect(() => {
    if (panelOpen) {
      window.requestAnimationFrame(() => {
        const target = Math.max(
          document.documentElement.scrollHeight,
          document.body.scrollHeight
        )
        window.scrollTo({ top: target, behavior: 'smooth' })
      })
    }
  }, [panelOpen])

  const onSendCode = async () => {
    const email = (form.getFieldValue('email') || '').trim()
    const name = (form.getFieldValue('name') || '').trim()
    if (!email) {
      message.error('请输入邮箱')
      return
    }
    setLoading(true)
    try {
      if (tab === 'login') {
        await requestLoginCode(email)
      } else {
        if (!name) {
          message.error('请输入昵称')
          setLoading(false)
          return
        }
        await requestSignupCode(email, name)
      }
      message.success('验证码已发送，请查收邮箱')
      setCodeSent(true)
    } catch (err: any) {
      const detail = err?.response?.data?.detail || '发送失败'
      if (tab === 'login' && typeof detail === 'string' && (detail.includes('不存在') || detail.includes('未注册'))) {
        handleMissingEmail(email)
      } else {
        message.error(detail)
      }
    } finally {
      setLoading(false)
    }
  }

  const onVerify = async () => {
    const email = (form.getFieldValue('email') || '').trim()
    const code = (form.getFieldValue('code') || '').trim()
    const name = (form.getFieldValue('name') || '').trim()
    if (!email || !code) {
      message.error('请输入邮箱与验证码')
      return
    }
    setLoading(true)
    try {
      const u = tab === 'login' ? await verifyLogin(email, code) : await verifySignup(email, code, name)
      setUser(u)
      setLoginVisible(false)
      message.success('登录成功')
      window.location.reload()
    } catch (err: any) {
      const detail = err?.response?.data?.detail || '校验失败'
      if (tab === 'login' && typeof detail === 'string' && (detail.includes('不存在') || detail.includes('未注册'))) {
        handleMissingEmail(email)
      } else {
        message.error(detail)
      }
    } finally {
      setLoading(false)
    }
  }

  const featureCopy = useMemo(
    () => [
      { icon: <ThunderboltOutlined />, text: '多源采集 + AI 评分与摘要' },
      { icon: <ExperimentOutlined />, text: '按管线权重生成推送' },
      { icon: <MailOutlined />, text: '支持邮件 / 飞书送达与退订' }
    ],
    []
  )

  return (
    <div className="welcome-shell">
      <div className="welcome-topbar">
        <Button
          size="middle"
          className="topbar-toggle"
          icon={themeToggleIcon}
          onClick={onToggleTheme}
          type="default"
        >
          {themeToggleLabel}
        </Button>
      </div>
      <div className="welcome-content">
        <div className="welcome-hero">
          <div className="welcome-pill">情报鸭 · AI资讯中枢</div>
          <h1>
            让 AI 每天收集
            <br />
            并过滤出高价值的资讯
          </h1>
          <p className="welcome-lead">
            每天9:30，自动抓取多源资讯，用AI评估资讯价值与AI摘要，按价值由高低排序推送到邮件/飞书。可以在这自定义你的推送。
          </p>
          <div className="welcome-tags">
            {featureCopy.map((item) => (
              <Tag key={item.text} icon={item.icon} color="blue">
                {item.text}
              </Tag>
            ))}
          </div>
          <div className={`welcome-bottom-cta ${panelOpen ? 'cta-hidden' : 'cta-visible'}`}>
            <Button
              size="large"
              type="primary"
              className="welcome-cta"
              icon={<ArrowRightOutlined />}
              onClick={handleStart}
              disabled={panelOpen}
            >
              开始使用
            </Button>
            <div className="welcome-hint">无需安装，邮箱验证即可登录 / 注册</div>
          </div>
        </div>
        <div className="welcome-visuals">
          <div className="visual-dots" />
          <div
            className="visual-card"
            style={{ backgroundImage: `url(${heroShots[0]})` }}
            onClick={() => setPreviewSrc(heroShots[0])}
          />
          <div
            className="visual-card secondary"
            style={{ backgroundImage: `url(${heroShots[1]})` }}
            onClick={() => setPreviewSrc(heroShots[1])}
          />
          <div
            className="visual-card tertiary"
            style={{ backgroundImage: `url(${heroShots[2]})` }}
            onClick={() => setPreviewSrc(heroShots[2])}
          />
          <div className="visual-blur" />
          <div className="visuals-fade-bottom" />
        </div>
      </div>

      <div className={`welcome-auth ${panelOpen ? 'open' : ''}`} ref={authRef}>
        <div className="auth-header">
          <div>
            <div className="auth-title">登录 / 注册</div>
            <div className="auth-desc">暂仅支持邮箱登录/注册</div>
          </div>
          {!panelOpen && (
            <Button type="link" onClick={handleStart}>
              立即展开
            </Button>
          )}
        </div>
        <Tabs
          activeKey={tab}
          onChange={(k) => {
            setTab(k as TabKey)
            setCodeSent(false)
            form.resetFields()
          }}
          items={[
            { key: 'login', label: '登录' },
            { key: 'signup', label: '注册' }
          ]}
        />
        <Form form={form} layout="vertical">
          <Form.Item name="email" label="邮箱" rules={[{ required: true, message: '请输入邮箱' }]}>
            <Input size="large" placeholder="you@example.com" />
          </Form.Item>
          {tab === 'signup' && (
            <Form.Item name="name" label="昵称" rules={[{ required: true, message: '请输入昵称' }]}>
              <Input size="large" placeholder="你的昵称" />
            </Form.Item>
          )}
          {codeSent && (
            <Form.Item name="code" label="验证码" rules={[{ required: true, message: '请输入验证码' }]}>
              <Input size="large" placeholder="4位数字" maxLength={6} />
            </Form.Item>
          )}
          <div className="auth-actions">
            {!codeSent ? (
              <Button type="primary" size="large" onClick={onSendCode} loading={loading} className="auth-primary">
                发送验证码
              </Button>
            ) : (
              <Button type="primary" size="large" onClick={onVerify} loading={loading} className="auth-primary">
                校验并登录
              </Button>
            )}
            {codeSent && (
              <Button size="large" onClick={onSendCode} disabled={loading}>
                重新发送
              </Button>
            )}
          </div>
        </Form>
      </div>

      {previewSrc && (
        <div className="preview-overlay" onClick={() => setPreviewSrc(null)}>
          <img src={previewSrc} alt="预览" className="preview-img" />
          <div className="preview-hint">点击图片或空白处收起</div>
        </div>
      )}
    </div>
  )
}
