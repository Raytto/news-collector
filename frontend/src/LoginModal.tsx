import { useEffect, useState } from 'react'
import { Button, Form, Input, Modal, Tabs, message } from 'antd'
import { requestLoginCode, requestSignupCode, verifyLogin, verifySignup } from './api'
import { useAuth } from './auth'

export default function LoginModal() {
  const { loginVisible, setLoginVisible, setUser } = useAuth()
  const [tab, setTab] = useState<'login' | 'signup'>('login')
  const [loading, setLoading] = useState(false)
  const [form] = Form.useForm()
  const [codeSent, setCodeSent] = useState(false)

  useEffect(() => {
    if (!loginVisible) {
      form.resetFields()
      setCodeSent(false)
      setTab('login')
    }
  }, [loginVisible])

  const handleMissingEmail = (email: string) => {
    setTab('signup')
    setCodeSent(false)
    form.setFieldsValue({ email })
    message.error('邮箱未注册，已自动切换到注册模式')
  }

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
      // 登录成功后刷新页面，以便重新拉取数据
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

  return (
    <Modal
      destroyOnClose
      title={
        <span style={{ fontSize: 22, fontWeight: 600 }}>
          {tab === 'login' ? '登录' : '注册'}
        </span>
      }
      open={loginVisible}
      onCancel={() => setLoginVisible(false)}
      footer={null}
      centered
      width={640}
      bodyStyle={{ padding: 32 }}
    >
      <Tabs
        activeKey={tab}
        onChange={(k) => {
          setTab(k as 'login' | 'signup')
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
        <div style={{ display: 'flex', gap: 16, marginTop: 8 }}>
          {!codeSent ? (
            <Button type="primary" size="large" onClick={onSendCode} loading={loading} style={{ minWidth: 160 }}>
              发送验证码
            </Button>
          ) : (
            <Button type="primary" size="large" onClick={onVerify} loading={loading} style={{ minWidth: 180 }}>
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
    </Modal>
  )
}
