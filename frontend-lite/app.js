(() => {
  const API_BASE = '/api'
  const LANDING_SHOTS = [
    '/landing/PixPin_2025-12-04_19-33-19.png',
    '/landing/PixPin_2025-12-04_19-16-01.png',
    '/landing/PixPin_2025-12-04_19-16-19.png'
  ]
  const FALLBACK_METRICS = [
    { key: 'timeliness', label_zh: '时效性', default_weight: 0.14, sort_order: 10 },
    { key: 'game_relevance', label_zh: '游戏相关性', default_weight: 0.2, sort_order: 20 },
    { key: 'mobile_game_relevance', label_zh: '手游相关性', default_weight: 0.09, sort_order: 30 },
    { key: 'ai_relevance', label_zh: 'AI相关性', default_weight: 0.14, sort_order: 40 },
    { key: 'tech_relevance', label_zh: '科技相关性', default_weight: 0.11, sort_order: 50 },
    { key: 'quality', label_zh: '文章质量', default_weight: 0.13, sort_order: 60 },
    { key: 'insight', label_zh: '洞察力', default_weight: 0.08, sort_order: 70 },
    { key: 'depth', label_zh: '深度', default_weight: 0.06, sort_order: 80 },
    { key: 'novelty', label_zh: '新颖度', default_weight: 0.05, sort_order: 90 }
  ]
  const SEARCH_FIELDS = [
    ['title', '标题'],
    ['link', '链接'],
    ['detail', '正文 detail'],
    ['ai_summary', 'AI 摘要'],
    ['ai_summary_long', 'AI 长摘要'],
    ['ai_comment', 'AI 评价'],
    ['ai_key_concepts', 'AI 关键概念']
  ]
  const WEEKDAY_PRESETS = {
    every: [1, 2, 3, 4, 5, 6, 7],
    workday: [1, 2, 3, 4, 5],
    weekend: [6, 7],
    none: null
  }
  const WRITER_OPTIONS = [
    { value: 'info_html', label: 'info_html' },
    { value: 'feishu_md', label: 'feishu_md' }
  ]

  const app = document.getElementById('app')
  const toastRoot = document.getElementById('toast-root')
  const state = {
    sessionReady: false,
    user: null,
    visibility: null,
    theme: localStorage.getItem('agentduck-theme') || 'dark',
    route: location.pathname,
    authTab: 'login',
    authCodeSent: false,
    authPanelOpen: false,
    authLoading: false,
    previewSrc: null,
    cache: {},
    page: {},
    modal: null,
    push: {
      visible: false,
      pipelineId: null,
      pipelineName: '',
      percent: 0,
      status: 'active',
      stageIndex: 0,
      stages: []
    },
    progressTimer: null,
    pipelineForm: null
  }

  function esc(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;')
  }

  function attr(value) {
    return esc(value).replaceAll('\n', '&#10;')
  }

  function toNumber(value) {
    if (typeof value === 'number' && Number.isFinite(value)) return value
    if (typeof value === 'string') {
      const trimmed = value.trim()
      if (!trimmed) return undefined
      const parsed = Number(trimmed)
      if (Number.isFinite(parsed)) return parsed
    }
    return undefined
  }

  function normalizeArray(values) {
    if (!Array.isArray(values)) return []
    const seen = new Set()
    values.forEach((item) => {
      const value = String(item ?? '').trim()
      if (value && !seen.has(value)) seen.add(value)
    })
    return Array.from(seen)
  }

  function formatDate(value) {
    if (!value) return '—'
    const text = String(value)
    return text.replace('T', ' ').replace(/\.\d+Z?$/, '')
  }

  function qs(params) {
    const sp = new URLSearchParams()
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value === undefined || value === null || value === '') return
      sp.set(key, String(value))
    })
    const s = sp.toString()
    return s ? `?${s}` : ''
  }

  function routeParams() {
    return new URLSearchParams(location.search)
  }

  function notify(message, type = 'info') {
    const node = document.createElement('div')
    node.className = `toast ${type}`
    node.textContent = message
    toastRoot.appendChild(node)
    setTimeout(() => node.remove(), 3200)
  }

  async function api(path, options = {}) {
    const init = {
      method: options.method || 'GET',
      credentials: 'same-origin',
      headers: { ...(options.headers || {}) }
    }
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json'
      init.body = JSON.stringify(options.body)
    }
    const res = await fetch(`${API_BASE}${path}`, init)
    if (res.status === 401) {
      state.user = null
      state.visibility = null
      if (!location.pathname.startsWith('/unsubscribe')) {
        state.authPanelOpen = false
        render()
      }
      throw new Error('请先登录')
    }
    if (!res.ok) {
      let detail = ''
      try {
        const data = await res.json()
        detail = typeof data?.detail === 'string' ? data.detail : JSON.stringify(data?.detail || data)
      } catch {
        detail = res.statusText
      }
      throw new Error(detail || `请求失败：${res.status}`)
    }
    const text = await res.text()
    if (!text) return null
    try {
      return JSON.parse(text)
    } catch {
      return text
    }
  }

  const get = (path, params) => api(`${path}${qs(params)}`)
  const post = (path, body) => api(path, { method: 'POST', body })
  const put = (path, body) => api(path, { method: 'PUT', body })
  const patch = (path, body) => api(path, { method: 'PATCH', body })
  const del = (path) => api(path, { method: 'DELETE' })

  function nav(path) {
    history.pushState({}, '', path)
    state.route = location.pathname
    state.modal = null
    if (!path.startsWith('/edit') && path !== '/new') state.pipelineForm = null
    render()
  }

  window.addEventListener('popstate', () => {
    state.route = location.pathname
    state.modal = null
    render()
  })

  function setTheme(next) {
    state.theme = next
    localStorage.setItem('agentduck-theme', next)
    document.body.setAttribute('data-theme-mode', next)
  }

  function getError(err, fallback = '操作失败') {
    return err?.message || fallback
  }

  function table(headers, rows, emptyText = '暂无数据', className = '') {
    return `
      <div class="table-wrap">
        <table class="${className}">
          <thead><tr>${headers.map((h) => `<th style="${h.style || ''}">${esc(h.label)}</th>`).join('')}</tr></thead>
          <tbody>
            ${
              rows.length
                ? rows.join('')
                : `<tr><td colspan="${headers.length}"><div class="empty">${esc(emptyText)}</div></td></tr>`
            }
          </tbody>
        </table>
      </div>`
  }

  function switchHtml(checked, attrs = '') {
    return `<label class="switch"><input type="checkbox" ${checked ? 'checked' : ''} ${attrs}></label>`
  }

  function tag(text, color = '') {
    return `<span class="tag ${color}">${esc(text)}</span>`
  }

  function boolNum(value) {
    return value === true || value === 1 || value === '1' || value === 'true' ? 1 : 0
  }

  function fieldValue(form, name) {
    const el = form.elements[name]
    if (!el) return ''
    if (el.type === 'checkbox') return el.checked
    return el.value
  }

  function formDataObject(form) {
    const fd = new FormData(form)
    const data = {}
    fd.forEach((value, key) => {
      if (data[key] !== undefined) {
        data[key] = Array.isArray(data[key]) ? [...data[key], value] : [data[key], value]
      } else {
        data[key] = value
      }
    })
    return data
  }

  function invalidate(...keys) {
    keys.forEach((key) => delete state.cache[key])
  }

  function ensure(key, loader) {
    let entry = state.cache[key]
    if (!entry) {
      entry = { loading: true, data: null, error: null }
      state.cache[key] = entry
      loader()
        .then((data) => {
          entry.data = data
          entry.error = null
        })
        .catch((err) => {
          entry.error = getError(err)
        })
        .finally(() => {
          entry.loading = false
          render()
        })
    }
    return entry
  }

  async function refreshSession() {
    try {
      const user = await get('/me')
      state.user = user
      try {
        state.visibility = await get('/me/visibility')
      } catch {
        state.visibility = null
      }
    } catch {
      state.user = null
      state.visibility = null
    } finally {
      state.sessionReady = true
      render()
    }
  }

  function render() {
    setTheme(state.theme)
    if (!state.sessionReady) {
      app.innerHTML = `<div class="initial-loader"><div class="loader-card"><div class="loader-title">情报鸭 · 控制台</div><div class="loader-dots"><span></span><span></span><span></span></div><div class="loader-tip">正在加载，请稍候...</div></div></div>`
      return
    }

    if (location.pathname.startsWith('/unsubscribe')) {
      app.innerHTML = renderUnsubscribe()
      bindUnsubscribe()
      return
    }

    if (!state.user) {
      app.innerHTML = renderWelcome()
      bindWelcome()
      return
    }

    app.innerHTML = renderShell(renderRoute()) + renderGlobalModal() + renderPushModal()
    bindShell()
    bindRoute()
    bindGlobalModal()
    bindPushModal()
  }

  function renderWelcome() {
    const authOpen = state.authPanelOpen
    return `
      <div class="welcome-shell">
        <div class="welcome-topbar">
          <button class="btn" data-action="theme">${state.theme === 'dark' ? '浅色模式' : '深色模式'}</button>
        </div>
        <div class="welcome-content">
          <div class="welcome-hero">
            <div class="welcome-pill">情报鸭 · AI资讯中枢</div>
            <h1>让 AI 每天收集<br>并过滤出高价值的资讯</h1>
            <p class="welcome-lead">每天9:30，自动抓取多源资讯，用AI评估资讯价值与AI摘要，按价值由高低排序推送到邮件/飞书。可以在这自定义你的推送。</p>
            <div class="welcome-tags">
              ${tag('多源采集 + AI 评分与摘要')}
              ${tag('按管线权重生成推送')}
              ${tag('支持邮件 / 飞书送达与退订')}
            </div>
            ${
              authOpen
                ? ''
                : `<div class="welcome-bottom-cta"><button class="btn primary welcome-cta" data-action="open-auth">开始使用 →</button><div class="welcome-hint">无需安装，邮箱验证即可登录 / 注册</div></div>`
            }
          </div>
          <div class="welcome-visuals">
            <div class="visual-dots"></div>
            ${LANDING_SHOTS.map((src, idx) => `<div class="visual-card ${idx === 1 ? 'secondary' : idx === 2 ? 'tertiary' : ''}" data-preview="${src}" style="background-image:url('${src}')"></div>`).join('')}
            <div class="visual-blur"></div>
          </div>
        </div>
        ${
          authOpen
            ? `<div class="welcome-auth">
                <div class="auth-header">
                  <div><div class="auth-title">登录 / 注册</div><div class="auth-desc">暂仅支持邮箱登录/注册</div></div>
                </div>
                ${renderAuthForm()}
              </div>`
            : ''
        }
        ${
          state.previewSrc
            ? `<div class="preview-overlay" data-action="close-preview"><img src="${attr(state.previewSrc)}" alt="预览" class="preview-img"><div class="muted" style="color:#fff;margin-top:12px">点击图片或空白处收起</div></div>`
            : ''
        }
      </div>`
  }

  function renderAuthForm() {
    return `
      <div class="tabs">
        <div class="tab ${state.authTab === 'login' ? 'active' : ''}" data-auth-tab="login">登录</div>
        <div class="tab ${state.authTab === 'signup' ? 'active' : ''}" data-auth-tab="signup">注册</div>
      </div>
      <form id="auth-form">
        <div class="field"><label>邮箱</label><input class="input" name="email" placeholder="you@example.com" required></div>
        ${state.authTab === 'signup' ? `<div class="field"><label>昵称</label><input class="input" name="name" placeholder="你的昵称" required></div>` : ''}
        ${state.authCodeSent ? `<div class="field"><label>验证码</label><input class="input" name="code" placeholder="4位数字" maxlength="6" required></div>` : ''}
        <div class="actions">
          <button class="btn primary" type="submit" ${state.authLoading ? 'disabled' : ''}>${state.authCodeSent ? '校验并登录' : '发送验证码'}</button>
          ${state.authCodeSent ? `<button class="btn" type="button" data-action="resend-code" ${state.authLoading ? 'disabled' : ''}>重新发送</button>` : ''}
        </div>
      </form>`
  }

  function bindWelcome() {
    app.querySelector('[data-action="theme"]')?.addEventListener('click', () => {
      setTheme(state.theme === 'dark' ? 'light' : 'dark')
      render()
    })
    app.querySelector('[data-action="open-auth"]')?.addEventListener('click', () => {
      state.authPanelOpen = true
      render()
      setTimeout(() => document.querySelector('.welcome-auth')?.scrollIntoView({ behavior: 'smooth', block: 'end' }), 0)
    })
    app.querySelectorAll('[data-auth-tab]').forEach((el) => {
      el.addEventListener('click', () => {
        state.authTab = el.dataset.authTab
        state.authCodeSent = false
        render()
      })
    })
    app.querySelectorAll('[data-preview]').forEach((el) => {
      el.addEventListener('click', () => {
        state.previewSrc = el.dataset.preview
        render()
      })
    })
    app.querySelector('[data-action="close-preview"]')?.addEventListener('click', () => {
      state.previewSrc = null
      render()
    })
    app.querySelector('#auth-form')?.addEventListener('submit', (event) => {
      event.preventDefault()
      state.authCodeSent ? verifyAuth() : sendAuthCode()
    })
    app.querySelector('[data-action="resend-code"]')?.addEventListener('click', () => sendAuthCode())
  }

  async function sendAuthCode() {
    const form = document.getElementById('auth-form')
    const data = formDataObject(form)
    const email = String(data.email || '').trim()
    const name = String(data.name || '').trim()
    if (!email) return notify('请输入邮箱', 'error')
    if (state.authTab === 'signup' && !name) return notify('请输入昵称', 'error')
    state.authLoading = true
    render()
    try {
      if (state.authTab === 'login') {
        await post('/auth/login/code', { email })
      } else {
        await post('/auth/signup/code', { email, name })
      }
      state.authCodeSent = true
      notify('验证码已发送，请查收邮箱', 'success')
    } catch (err) {
      const message = getError(err, '发送失败')
      if (state.authTab === 'login' && (message.includes('不存在') || message.includes('未注册'))) {
        state.authTab = 'signup'
        state.authCodeSent = false
        notify('邮箱未注册，已切换到注册模式', 'error')
      } else {
        notify(message, 'error')
      }
    } finally {
      state.authLoading = false
      render()
    }
  }

  async function verifyAuth() {
    const form = document.getElementById('auth-form')
    const data = formDataObject(form)
    const email = String(data.email || '').trim()
    const code = String(data.code || '').trim()
    const name = String(data.name || '').trim()
    if (!email || !code) return notify('请输入邮箱与验证码', 'error')
    state.authLoading = true
    render()
    try {
      state.user =
        state.authTab === 'login'
          ? await post('/auth/login/verify', { email, code })
          : await post('/auth/signup/verify', { email, code, name })
      try {
        state.visibility = await get('/me/visibility')
      } catch {
        state.visibility = null
      }
      state.authPanelOpen = false
      state.authCodeSent = false
      notify('登录成功', 'success')
    } catch (err) {
      notify(getError(err, '校验失败'), 'error')
    } finally {
      state.authLoading = false
      render()
    }
  }

  function renderShell(content) {
    const isAdmin = state.user?.is_admin === 1
    const navGroups = [
      ['我的', [['/', '☰', '我的推送']]],
      [
        '查看',
        [
          ['/infos', '▤', '所有资讯'],
          ['/sources', '⑂', '所有来源'],
          ['/evaluators', '◎', '评估器'],
          ['/ai-metrics', '◇', 'AI指标']
        ]
      ]
    ]
    if (isAdmin) {
      navGroups.push([
        '管理',
        [
          ['/pipelines/all', '☷', '所有推送'],
          ['/categories', '#', '来源类别'],
          ['/users', '♙', '用户管理'],
          ['/pipeline-classes', '▣', '推送类别']
        ]
      ])
    }
    return `
      <div class="app-layout">
        <aside class="app-sider">
          <div class="sider-brand">情报鸭 · 控制台</div>
          <div class="nav-scroll">
            ${navGroups
              .map(
                ([title, items]) => `
                <div class="nav-group-title">${esc(title)}</div>
                ${items.map(([href, icon, label]) => `<a class="nav-link ${isActive(href) ? 'active' : ''}" data-nav="${href}"><span>${icon}</span><span>${esc(label)}</span></a>`).join('')}`
              )
              .join('')}
          </div>
          <div class="sider-footer">
            <div class="sider-user">
              <span class="avatar">${esc((state.user?.name || 'U').slice(0, 1))}</span>
              <div style="min-width:0;flex:1">
                <div class="sider-name">${esc(state.user?.name || state.user?.email || '用户')}</div>
                <div class="sider-role">${isAdmin ? '管理员' : '普通用户'}</div>
              </div>
            </div>
            <div class="actions" style="padding:8px 6px 0">
              <button class="btn small" data-action="theme">${state.theme === 'dark' ? '浅色' : '深色'}</button>
              <button class="btn small" data-action="logout">退出登录</button>
            </div>
          </div>
        </aside>
        <main class="app-main">${content}</main>
      </div>`
  }

  function isActive(href) {
    const path = location.pathname
    if (href === '/') return path === '/'
    return path.startsWith(href)
  }

  function bindShell() {
    app.querySelectorAll('[data-nav]').forEach((el) => el.addEventListener('click', () => nav(el.dataset.nav)))
    app.querySelector('[data-action="theme"]')?.addEventListener('click', () => {
      setTheme(state.theme === 'dark' ? 'light' : 'dark')
      render()
    })
    app.querySelector('[data-action="logout"]')?.addEventListener('click', async () => {
      try {
        await post('/auth/logout')
      } finally {
        state.user = null
        state.visibility = null
        state.authPanelOpen = true
        invalidate()
        render()
      }
    })
  }

  function renderRoute() {
    const path = location.pathname
    if (path === '/' || path === '/pipelines/all') return renderPipelines(path === '/pipelines/all' ? 'all' : 'mine')
    if (path === '/new' || path.startsWith('/edit/')) return renderPipelineForm()
    if (path === '/infos') return renderInfos()
    if (path === '/sources') return renderSources()
    if (path === '/categories') return renderCategories()
    if (path === '/ai-metrics') return renderAiMetrics()
    if (path === '/evaluators') return renderEvaluators()
    if (path === '/users') return renderUsers()
    if (path === '/pipeline-classes') return renderPipelineClasses()
    return `<div class="panel"><div class="page-title">页面不存在</div><p class="muted">没有找到 ${esc(path)}</p></div>`
  }

  function bindRoute() {
    const path = location.pathname
    if (path === '/' || path === '/pipelines/all') bindPipelines()
    if (path === '/new' || path.startsWith('/edit/')) bindPipelineForm()
    if (path === '/infos') bindInfos()
    if (path === '/sources') bindSources()
    if (path === '/categories') bindCategories()
    if (path === '/ai-metrics') bindAiMetrics()
    if (path === '/evaluators') bindEvaluators()
    if (path === '/users') bindUsers()
    if (path === '/pipeline-classes') bindPipelineClasses()
  }

  function renderPipelines(mode) {
    const entry = ensure('pipelines', () => get('/pipelines'))
    const isAdmin = state.user?.is_admin === 1
    const list = Array.isArray(entry.data) ? entry.data : []
    const visible =
      isAdmin && mode === 'mine' ? list.filter((item) => item.owner_user_id === state.user.id) : list
    const headers = [
      { label: 'ID', style: 'width:70px' },
      { label: '名称' },
      ...(isAdmin ? [{ label: '创建者', style: 'width:150px' }] : []),
      { label: '启用', style: 'width:84px' },
      ...(isAdmin ? [{ label: 'Debug', style: 'width:84px' }] : []),
      { label: 'Writer' },
      { label: '星期', style: 'width:100px' },
      { label: '推送方式', style: 'width:110px' },
      { label: '操作', style: 'width:300px' }
    ]
    const rows = visible.map((r) => {
      const delivery = r.delivery_kind || (r.writer_type === 'feishu_md' ? 'feishu' : r.writer_type === 'info_html' ? 'email' : '')
      return `<tr>
        <td>${r.id}</td>
        <td><strong>${esc(r.name || `推送#${r.id}`)}</strong>${r.description ? `<div class="muted">${esc(r.description)}</div>` : ''}</td>
        ${isAdmin ? `<td>${r.owner_user_id ? `<button class="btn link small" data-nav-user="${r.owner_user_id}">${esc(r.owner_user_name || `用户#${r.owner_user_id}`)}</button>` : '—'}</td>` : ''}
        <td>${switchHtml(r.enabled === 1, `data-pipeline-toggle="${r.id}"`)}</td>
        ${isAdmin ? `<td>${switchHtml((r.debug_enabled || 0) === 1, `data-pipeline-debug="${r.id}"`)}</td>` : ''}
        <td>${delivery ? tag(delivery) : tag('未配置', 'gray')} ${r.writer_hours != null ? `<span class="muted">${r.writer_hours}h</span>` : ''}</td>
        <td>${tag(r.weekday_tag || '—', r.weekday_tag === '工作日' ? 'green' : r.weekday_tag === '周末' ? 'orange' : '')}</td>
        <td>${r.delivery_kind ? tag(r.delivery_kind, r.delivery_kind === 'email' ? '' : 'green') : tag('未配置', 'gray')}</td>
        <td>
          <div class="row-actions">
            <button class="btn small primary" data-edit-pipeline="${r.id}">编辑</button>
            <button class="btn small primary" data-copy-pipeline="${r.id}">复制</button>
            <button class="btn small primary" data-push-pipeline="${r.id}">立即推送</button>
            <button class="btn small danger" data-delete-pipeline="${r.id}">删除</button>
          </div>
        </td>
      </tr>`
    })
    return `
      <div class="page-head">
        <div><div class="page-title">${mode === 'all' ? '所有推送' : '我的推送'}</div><div class="page-desc">${mode === 'all' ? '查看并管理全部推送管线' : '启用后将每天9:30自动推送'}</div></div>
        <button class="btn primary" data-action="new-pipeline">＋ 新建推送</button>
      </div>
      ${entry.loading ? `<div class="panel">加载中...</div>` : entry.error ? `<div class="panel">${esc(entry.error)}</div>` : table(headers, rows, '暂无推送，创建你的第一个信息推送')}`
  }

  function bindPipelines() {
    app.querySelector('[data-action="new-pipeline"]')?.addEventListener('click', () => nav('/new'))
    app.querySelectorAll('[data-edit-pipeline]').forEach((el) => el.addEventListener('click', () => nav(`/edit/${el.dataset.editPipeline}`)))
    app.querySelectorAll('[data-nav-user]').forEach((el) => el.addEventListener('click', () => nav(`/users?id=${el.dataset.navUser}`)))
    app.querySelectorAll('[data-pipeline-toggle]').forEach((el) => {
      el.addEventListener('change', async () => {
        await updatePipelineSwitch(Number(el.dataset.pipelineToggle), { enabled: el.checked ? 1 : 0 })
      })
    })
    app.querySelectorAll('[data-pipeline-debug]').forEach((el) => {
      el.addEventListener('change', async () => {
        await updatePipelineSwitch(Number(el.dataset.pipelineDebug), { debug_enabled: el.checked ? 1 : 0 })
      })
    })
    app.querySelectorAll('[data-delete-pipeline]').forEach((el) => {
      el.addEventListener('click', async () => {
        if (!confirm('确定删除?')) return
        try {
          await del(`/pipelines/${el.dataset.deletePipeline}`)
          invalidate('pipelines')
          notify('已删除', 'success')
          render()
        } catch (err) {
          notify(getError(err, '删除失败'), 'error')
        }
      })
    })
    app.querySelectorAll('[data-copy-pipeline]').forEach((el) => {
      el.addEventListener('click', async () => {
        try {
          const data = await get(`/pipelines/${el.dataset.copyPipeline}`)
          const payload = {
            pipeline: { ...(data.pipeline || {}), name: `${data.pipeline?.name || ''}(副本)` },
            filters: data.filters,
            writer: data.writer,
            delivery: data.delivery
          }
          delete payload.pipeline.id
          await post('/pipelines', payload)
          invalidate('pipelines')
          notify('已复制管线', 'success')
          render()
        } catch (err) {
          notify(getError(err, '复制失败'), 'error')
        }
      })
    })
    app.querySelectorAll('[data-push-pipeline]').forEach((el) => {
      el.addEventListener('click', async () => triggerPush(Number(el.dataset.pushPipeline)))
    })
  }

  async function updatePipelineSwitch(id, changes) {
    const list = state.cache.pipelines?.data || []
    const item = list.find((p) => Number(p.id) === Number(id))
    if (!item) return
    try {
      await put(`/pipelines/${id}`, {
        pipeline: {
          name: item.name,
          enabled: changes.enabled ?? item.enabled,
          description: item.description || '',
          debug_enabled: changes.debug_enabled ?? item.debug_enabled
        }
      })
      invalidate('pipelines')
      notify('已更新', 'success')
      render()
    } catch (err) {
      notify(getError(err, '更新失败'), 'error')
      render()
    }
  }

  async function triggerPush(id) {
    const list = state.cache.pipelines?.data || []
    const item = list.find((p) => Number(p.id) === Number(id))
    state.push = {
      visible: true,
      pipelineId: id,
      pipelineName: item?.name || `推送#${id}`,
      percent: 0,
      status: 'active',
      stageIndex: 0,
      stages: [
        { key: 'collect', label: '源爬取', status: 'waiting', progress: 0 },
        { key: 'evaluate', label: 'AI评估', status: 'waiting', progress: 0 },
        { key: 'write', label: '撰写', status: 'waiting', progress: 0 },
        { key: 'deliver', label: '发送', status: 'waiting', progress: 0 }
      ]
    }
    render()
    startProgress(id, null)
    try {
      const res = await post(`/pipelines/${id}/push`)
      notify('已触发立即推送', 'success')
      if (res?.run_id) startProgress(id, res.run_id)
    } catch (err) {
      clearProgress()
      state.push.status = 'exception'
      state.push.error = getError(err, '触发失败')
      notify(state.push.error, 'error')
      render()
    }
  }

  function clearProgress() {
    if (state.progressTimer) clearInterval(state.progressTimer)
    state.progressTimer = null
  }

  function startProgress(id, runId) {
    clearProgress()
    const tick = async () => {
      try {
        const data = await get(`/pipelines/${id}/progress`, { run_id: runId || undefined })
        state.push.pipelineName = data.pipeline_name || state.push.pipelineName
        state.push.percent = Math.round(Math.max(0, Math.min(100, (data.overall_percent || 0) * 100)))
        state.push.stageIndex = data.stage_index || 0
        state.push.stages = Array.isArray(data.stages) ? data.stages : state.push.stages
        state.push.status = data.status === 'failed' ? 'exception' : data.status === 'success' ? 'success' : 'active'
        state.push.error = data.message || ''
        if (state.push.status !== 'active') clearProgress()
        render()
      } catch {}
    }
    tick()
    state.progressTimer = setInterval(tick, 1200)
  }

  function renderPushModal() {
    if (!state.push.visible) return ''
    const stages = state.push.stages || []
    return `<div class="modal-backdrop">
      <div class="modal">
        <div class="modal-head"><div class="modal-title">${state.push.status === 'exception' ? '推送失败' : '正在推送'}</div><button class="btn icon-btn" data-action="close-push">×</button></div>
        <div class="modal-body">
          <div style="font-weight:700;margin-bottom:12px">${esc(state.push.pipelineName || '正在执行推送')}</div>
          <div class="progress-bar"><span style="width:${state.push.status === 'success' ? 100 : state.push.percent}%"></span></div>
          <div class="muted" style="margin:8px 0 14px">${state.push.status === 'success' ? '100' : state.push.percent}%</div>
          <div class="steps">
            ${stages.map((s) => `<div class="step-line ${s.status === 'done' ? 'done' : s.status === 'failed' ? 'failed' : ''}"><strong>${esc(s.label || s.key)}</strong><div class="muted">${esc(s.message || '')}${typeof s.total === 'number' ? ` ${s.done || 0}/${s.total}${s.skipped ? ` (含跳过${s.skipped})` : ''}` : ''}</div></div>`).join('')}
          </div>
          ${state.push.status === 'exception' ? `<div style="color:var(--danger);margin-top:12px">${esc(state.push.error || '推送触发失败，请稍后重试。')}</div>` : '<div class="muted" style="margin-top:14px">执行进度由后台实时计算，按步骤依次推进。</div>'}
        </div>
      </div>
    </div>`
  }

  function bindPushModal() {
    app.querySelector('[data-action="close-push"]')?.addEventListener('click', () => {
      clearProgress()
      state.push.visible = false
      render()
    })
  }

  function renderInfos() {
    const filters = state.page.infos || { page: 1, pageSize: 20, q: '', category: '', source: '', searchFields: SEARCH_FIELDS.map((x) => x[0]) }
    state.page.infos = filters
    const catEntry = ensure('categories', () => get('/categories'))
    const srcEntry = ensure('sources', () => get('/sources'))
    const key = `infos:${JSON.stringify(filters)}`
    const entry = ensure(key, () =>
      get('/infos', {
        page: filters.page,
        page_size: filters.pageSize,
        category: filters.category || undefined,
        source: filters.source || undefined,
        q: filters.q || undefined,
        search_fields: filters.searchFields?.length ? filters.searchFields.join(',') : undefined
      })
    )
    const cats = Array.isArray(catEntry.data) ? catEntry.data : []
    const srcs = Array.isArray(srcEntry.data) ? srcEntry.data : []
    const items = Array.isArray(entry.data?.items) ? entry.data.items : []
    const rows = items.map((r) => `<tr>
      <td>${r.id}</td>
      <td><a href="${attr(r.link)}" target="_blank" rel="noreferrer">${esc(r.title)}</a></td>
      <td>${tag(r.source_label || r.source || '—')}</td>
      <td>${r.category ? tag(r.category_label || r.category, 'gray') : '—'}</td>
      <td>${esc(formatDate(r.publish))}</td>
      <td>${scoreTag(r.final_score)}</td>
      <td>${r.review_count ?? 0}</td>
      <td>${esc(formatDate(r.review_updated_at))}</td>
      <td><div class="row-actions"><button class="btn small" data-review="${r.id}">AI评价</button><button class="btn small" data-info-detail="${r.id}">详情</button></div></td>
    </tr>`)
    return `
      <div class="page-head"><div><div class="page-title">所有资讯</div><div class="page-desc">搜索、筛选和查看资讯详情及 AI 评价</div></div></div>
      <div class="panel" style="margin-bottom:14px">
        <div class="toolbar">
          <input class="input" id="info-q" placeholder="搜索关键词" value="${attr(filters.q)}">
          <button class="btn primary" data-action="info-search">搜索</button>
          <select class="select" id="info-category"><option value="">全部类别</option>${cats.map((c) => `<option value="${attr(c.key)}" ${filters.category === c.key ? 'selected' : ''}>${esc(c.label_zh || c.key)} (${esc(c.key)})</option>`).join('')}</select>
          <select class="select" id="info-source"><option value="">全部来源</option>${srcs.map((s) => `<option value="${attr(s.key)}" ${filters.source === s.key ? 'selected' : ''}>${esc(s.label_zh || s.key)} (${esc(s.key)})</option>`).join('')}</select>
          <button class="btn" data-action="info-reset">重置</button>
        </div>
        <div class="tag-row">
          ${SEARCH_FIELDS.map(([value, label]) => `<label class="switch" style="font-size:12px"><input type="checkbox" data-search-field="${value}" ${filters.searchFields.includes(value) ? 'checked' : ''}>${esc(label)}</label>`).join('')}
        </div>
      </div>
      ${entry.loading ? '<div class="panel">加载中...</div>' : table(
        [
          { label: 'ID' },
          { label: '标题' },
          { label: '来源' },
          { label: '类别' },
          { label: '发布时间' },
          { label: 'AI评分' },
          { label: '评估次数' },
          { label: '评估时间' },
          { label: '操作' }
        ],
        rows
      )}
      <div class="actions" style="justify-content:flex-end;margin-top:12px">
        <button class="btn" data-info-page="${Math.max(1, filters.page - 1)}" ${filters.page <= 1 ? 'disabled' : ''}>上一页</button>
        <span class="muted">第 ${filters.page} 页 / 共 ${entry.data?.total ?? 0} 条</span>
        <button class="btn" data-info-page="${filters.page + 1}" ${items.length < filters.pageSize ? 'disabled' : ''}>下一页</button>
      </div>`
  }

  function scoreTag(score) {
    const n = toNumber(score)
    if (n === undefined) return tag('未评估', 'gray')
    if (n >= 85) return tag(n.toFixed(1), 'green')
    if (n >= 70) return tag(n.toFixed(1))
    if (n >= 50) return tag(n.toFixed(1), 'orange')
    return tag(n.toFixed(1), 'red')
  }

  function bindInfos() {
    app.querySelector('[data-action="info-search"]')?.addEventListener('click', applyInfoFilters)
    app.querySelector('#info-q')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') applyInfoFilters()
    })
    app.querySelector('#info-category')?.addEventListener('change', applyInfoFilters)
    app.querySelector('#info-source')?.addEventListener('change', applyInfoFilters)
    app.querySelectorAll('[data-search-field]').forEach((el) => el.addEventListener('change', applyInfoFilters))
    app.querySelector('[data-action="info-reset"]')?.addEventListener('click', () => {
      state.page.infos = { page: 1, pageSize: 20, q: '', category: '', source: '', searchFields: SEARCH_FIELDS.map((x) => x[0]) }
      render()
    })
    app.querySelectorAll('[data-info-page]').forEach((el) => el.addEventListener('click', () => {
      state.page.infos.page = Number(el.dataset.infoPage)
      render()
    }))
    app.querySelectorAll('[data-info-detail]').forEach((el) => el.addEventListener('click', async () => openInfoDetail(Number(el.dataset.infoDetail))))
    app.querySelectorAll('[data-review]').forEach((el) => el.addEventListener('click', async () => openInfoReview(Number(el.dataset.review))))
  }

  function applyInfoFilters() {
    state.page.infos = {
      ...state.page.infos,
      page: 1,
      q: document.getElementById('info-q')?.value.trim() || '',
      category: document.getElementById('info-category')?.value || '',
      source: document.getElementById('info-source')?.value || '',
      searchFields: Array.from(document.querySelectorAll('[data-search-field]:checked')).map((el) => el.dataset.searchField)
    }
    render()
  }

  async function openInfoDetail(id) {
    try {
      const detail = await get(`/infos/${id}`)
      state.modal = { type: 'info-detail', detail }
      render()
    } catch (err) {
      notify(getError(err, '加载详情失败'), 'error')
    }
  }

  async function openInfoReview(id, evaluatorKey) {
    try {
      let review = await get(`/infos/${id}/ai_review`, { evaluator_key: evaluatorKey || undefined })
      if (!review.has_review && Array.isArray(review.available_evaluators) && review.available_evaluators[0]) {
        const key = review.available_evaluators[0].key
        review = await get(`/infos/${id}/ai_review`, { evaluator_key: key })
      }
      state.modal = { type: 'info-review', id, review }
      render()
    } catch (err) {
      notify(getError(err, '加载 AI 评价失败'), 'error')
    }
  }

  function renderCategories() {
    const entry = ensure('categories', () => get('/categories'))
    const isAdmin = state.user?.is_admin === 1
    const rows = (entry.data || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.key)}</td><td>${esc(r.label_zh)}</td>
      <td>${switchHtml(r.enabled === 1, `data-cat-enabled="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td>${switchHtml(r.allow_parallel === 1, `data-cat-parallel="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td>${esc(formatDate(r.updated_at))}</td>
      <td><button class="btn small" data-edit-category="${r.id}" ${isAdmin ? '' : 'disabled'}>编辑</button> <button class="btn small danger" data-delete-category="${r.id}" ${isAdmin ? '' : 'disabled'}>删除</button></td>
    </tr>`)
    return resourcePage('来源类别', '维护来源类别与抓取并行设置', '新建类别', 'new-category', entry, [
      { label: 'ID' },
      { label: 'Key' },
      { label: '名称' },
      { label: '启用' },
      { label: '允许并行抓取' },
      { label: '更新时间' },
      { label: '操作' }
    ], rows)
  }

  function bindCategories() {
    bindResourceCreate('new-category', 'category')
    bindSimpleSwitch('[data-cat-enabled]', 'categories', (id, checked) => put(`/categories/${id}`, { enabled: checked ? 1 : 0 }))
    bindSimpleSwitch('[data-cat-parallel]', 'categories', (id, checked) => put(`/categories/${id}`, { allow_parallel: checked ? 1 : 0 }))
    bindEditButtons('[data-edit-category]', 'category', 'categories', 'editCategory')
    bindDeleteButtons('[data-delete-category]', 'categories', (id) => del(`/categories/${id}`))
  }

  function renderSources() {
    const entry = ensure('sources', () => get('/sources'))
    ensure('categories', () => get('/categories'))
    const isAdmin = state.user?.is_admin === 1
    const rows = (entry.data || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.key)}</td><td>${esc(r.label_zh)}</td><td>${tag(r.category_label ? `${r.category_label} (${r.category_key})` : r.category_key)}</td>
      <td class="pre">${esc(r.script_path)}</td><td>${Array.isArray(r.addresses) ? r.addresses.length : 0}</td>
      <td>${switchHtml(r.enabled === 1, `data-source-enabled="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td>${esc(formatDate(r.updated_at))}</td>
      <td><button class="btn small" data-edit-source="${r.id}" ${isAdmin ? '' : 'disabled'}>编辑</button> <button class="btn small danger" data-delete-source="${r.id}" ${isAdmin ? '' : 'disabled'}>删除</button></td>
    </tr>`)
    return resourcePage('所有来源', '维护采集脚本、类别和地址列表', '新建来源', 'new-source', entry, [
      { label: 'ID' },
      { label: 'Key' },
      { label: '名称' },
      { label: '类别' },
      { label: '脚本路径' },
      { label: '地址数' },
      { label: '启用' },
      { label: '更新时间' },
      { label: '操作' }
    ], rows)
  }

  function bindSources() {
    bindResourceCreate('new-source', 'source')
    bindSimpleSwitch('[data-source-enabled]', 'sources', (id, checked) => put(`/sources/${id}`, { enabled: checked ? 1 : 0 }))
    bindEditButtons('[data-edit-source]', 'source', 'sources', 'editSource')
    bindDeleteButtons('[data-delete-source]', 'sources', (id) => del(`/sources/${id}`))
  }

  function renderAiMetrics() {
    const entry = ensure('aiMetrics', () => get('/ai-metrics'))
    const isAdmin = state.user?.is_admin === 1
    const rows = (entry.data || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.key)}</td><td>${esc(r.label_zh)}</td><td>${r.default_weight ?? '—'}</td><td>${r.sort_order ?? 0}</td>
      <td>${switchHtml(r.active === 1, `data-metric-active="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td>${esc(formatDate(r.updated_at))}</td>
      <td><button class="btn small" data-edit-metric="${r.id}" ${isAdmin ? '' : 'disabled'}>编辑</button> <button class="btn small danger" data-delete-metric="${r.id}" ${isAdmin ? '' : 'disabled'}>删除</button></td>
    </tr>`)
    return resourcePage('AI指标', '维护评估模型使用的评分维度', '新建指标', 'new-metric', entry, [
      { label: 'ID' },
      { label: 'Key' },
      { label: '名称' },
      { label: '默认权重' },
      { label: '排序' },
      { label: '启用' },
      { label: '更新时间' },
      { label: '操作' }
    ], rows)
  }

  function bindAiMetrics() {
    bindResourceCreate('new-metric', 'metric')
    bindSimpleSwitch('[data-metric-active]', 'aiMetrics', (id, checked) => put(`/ai-metrics/${id}`, { active: checked ? 1 : 0 }))
    bindEditButtons('[data-edit-metric]', 'metric', 'aiMetrics', 'editMetric')
    bindDeleteButtons('[data-delete-metric]', 'aiMetrics', (id) => del(`/ai-metrics/${id}`))
  }

  function renderEvaluators() {
    const entry = ensure('evaluators', () => get('/evaluators'))
    ensure('aiMetrics', () => get('/ai-metrics'))
    const isAdmin = state.user?.is_admin === 1
    const rows = (entry.data || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.key)}</td><td><strong>${esc(r.label_zh)}</strong><div class="muted">${esc(r.description || '')}</div></td>
      <td>${r.visibility === 'restricted' ? tag(`私有${r.whitelist_count ? ` · ${r.whitelist_count} 人` : ''}`, 'red') : tag('公开', 'green')}</td>
      <td><div class="tag-row">${(r.metrics || []).map((m) => tag(m, 'gray')).join('')}</div></td>
      <td>${switchHtml(r.active === 1, `data-evaluator-active="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td>${esc(formatDate(r.updated_at))}</td>
      <td><button class="btn small" data-edit-evaluator="${r.id}" ${isAdmin ? '' : 'disabled'}>编辑</button> <button class="btn small danger" data-delete-evaluator="${r.id}" ${isAdmin ? '' : 'disabled'}>删除</button></td>
    </tr>`)
    return resourcePage('评估器', '维护 AI 评估器、Prompt、指标和可见性', '新建评估器', 'new-evaluator', entry, [
      { label: 'ID' },
      { label: 'Key' },
      { label: '名称' },
      { label: '可见性' },
      { label: '指标' },
      { label: '启用' },
      { label: '更新时间' },
      { label: '操作' }
    ], rows)
  }

  function bindEvaluators() {
    bindResourceCreate('new-evaluator', 'evaluator')
    bindSimpleSwitch('[data-evaluator-active]', 'evaluators', (id, checked) => put(`/evaluators/${id}`, { active: checked ? 1 : 0 }))
    bindEditButtons('[data-edit-evaluator]', 'evaluator', 'evaluators', 'editEvaluator')
    bindDeleteButtons('[data-delete-evaluator]', 'evaluators', (id) => del(`/evaluators/${id}`))
  }

  function renderPipelineClasses() {
    const entry = ensure('pipelineClasses', () => get('/pipeline-classes'))
    ensure('categories', () => get('/categories'))
    ensure('evaluators', () => get('/evaluators'))
    const isAdmin = state.user?.is_admin === 1
    const rows = (entry.data || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.key)}</td><td><strong>${esc(r.label_zh)}</strong><div class="muted">${esc(r.description || '')}</div></td>
      <td>${r.visibility === 'restricted' ? tag(`私有${r.whitelist_count ? ` · ${r.whitelist_count} 人` : ''}`, 'red') : tag('公开', 'green')}</td>
      <td>${switchHtml(r.enabled === 1, `data-class-enabled="${r.id}" ${isAdmin ? '' : 'disabled'}`)}</td>
      <td><div class="tag-row">${(r.categories || []).map((x) => tag(x, 'gray')).join('')}</div></td>
      <td><div class="tag-row">${(r.evaluators || []).map((x) => tag(x)).join('')}</div></td>
      <td><div class="tag-row">${(r.writers || []).map((x) => tag(x, 'green')).join('')}</div></td>
      <td>${esc(formatDate(r.updated_at))}</td>
      <td><button class="btn small" data-edit-class="${r.id}" ${isAdmin ? '' : 'disabled'}>编辑</button> <button class="btn small danger" data-delete-class="${r.id}" ${isAdmin ? '' : 'disabled'}>删除</button></td>
    </tr>`)
    return resourcePage('推送类别', '维护推送类别的允许范围和可见性', '新建推送类别', 'new-class', entry, [
      { label: 'ID' },
      { label: 'Key' },
      { label: '名称' },
      { label: '可见性' },
      { label: '启用' },
      { label: '允许类别' },
      { label: '允许评估器' },
      { label: '允许 Writer' },
      { label: '更新时间' },
      { label: '操作' }
    ], rows)
  }

  function bindPipelineClasses() {
    bindResourceCreate('new-class', 'pipelineClass')
    bindSimpleSwitch('[data-class-enabled]', 'pipelineClasses', (id, checked) => put(`/pipeline-classes/${id}`, { enabled: checked ? 1 : 0 }))
    bindEditButtons('[data-edit-class]', 'pipelineClass', 'pipelineClasses', 'editClass')
    bindDeleteButtons('[data-delete-class]', 'pipelineClasses', (id) => del(`/pipeline-classes/${id}`))
  }

  function renderUsers() {
    const page = state.page.users || { page: 1, pageSize: 20, q: routeParams().get('id') ? '' : '' }
    state.page.users = page
    const entry = ensure(`users:${JSON.stringify(page)}`, () => get('/admin/users', { page: page.page, page_size: page.pageSize, q: page.q || undefined }))
    const rows = (entry.data?.items || []).map((r) => `<tr>
      <td>${r.id}</td><td>${esc(r.email)}</td><td>${esc(r.name)}</td>
      <td>${switchHtml(r.is_admin === 1, `data-user-admin="${r.id}"`)}</td>
      <td>${switchHtml(r.enabled === 1, `data-user-enabled="${r.id}"`)}</td>
      <td>${esc(formatDate(r.created_at))}</td><td>${esc(formatDate(r.last_login_at))}</td>
      <td><button class="btn small" data-user-detail="${r.id}">详情</button></td>
    </tr>`)
    return `
      <div class="page-head"><div><div class="page-title">用户管理</div><div class="page-desc">查看用户、权限和其推送管线</div></div></div>
      <div class="toolbar"><input class="input" id="user-q" placeholder="邮箱或昵称" value="${attr(page.q || '')}"><button class="btn primary" data-action="user-search">搜索</button></div>
      ${entry.loading ? '<div class="panel">加载中...</div>' : table([
        { label: 'ID' },
        { label: '邮箱' },
        { label: '昵称' },
        { label: '管理员' },
        { label: '启用' },
        { label: '创建时间' },
        { label: '最近登录' },
        { label: '操作' }
      ], rows)}
      <div class="actions" style="justify-content:flex-end;margin-top:12px">
        <button class="btn" data-user-page="${Math.max(1, page.page - 1)}" ${page.page <= 1 ? 'disabled' : ''}>上一页</button>
        <span class="muted">第 ${page.page} 页 / 共 ${entry.data?.total ?? 0} 条</span>
        <button class="btn" data-user-page="${page.page + 1}" ${(entry.data?.items || []).length < page.pageSize ? 'disabled' : ''}>下一页</button>
      </div>`
  }

  function bindUsers() {
    app.querySelector('[data-action="user-search"]')?.addEventListener('click', () => {
      state.page.users = { ...state.page.users, page: 1, q: document.getElementById('user-q')?.value.trim() || '' }
      render()
    })
    app.querySelector('#user-q')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        state.page.users = { ...state.page.users, page: 1, q: e.currentTarget.value.trim() }
        render()
      }
    })
    app.querySelectorAll('[data-user-page]').forEach((el) => el.addEventListener('click', () => {
      state.page.users.page = Number(el.dataset.userPage)
      render()
    }))
    bindSimpleSwitch('[data-user-admin]', 'users', (id, checked) => patch(`/admin/users/${id}`, { is_admin: checked ? 1 : 0 }), true)
    bindSimpleSwitch('[data-user-enabled]', 'users', (id, checked) => patch(`/admin/users/${id}`, { enabled: checked ? 1 : 0 }), true)
    app.querySelectorAll('[data-user-detail]').forEach((el) => el.addEventListener('click', async () => {
      try {
        state.modal = { type: 'user-detail', data: await get(`/admin/users/${el.dataset.userDetail}`) }
        render()
      } catch (err) {
        notify(getError(err, '加载用户详情失败'), 'error')
      }
    }))
    const idFromUrl = routeParams().get('id')
    if (idFromUrl && !state.page.userAutoOpened) {
      state.page.userAutoOpened = true
      get(`/admin/users/${idFromUrl}`).then((data) => {
        state.modal = { type: 'user-detail', data }
        render()
      }).catch(() => {})
    }
  }

  function resourcePage(title, desc, createLabel, createAction, entry, headers, rows) {
    return `
      <div class="page-head">
        <div><div class="page-title">${esc(title)}</div><div class="page-desc">${esc(desc)}</div></div>
        <button class="btn primary" data-action="${createAction}" ${state.user?.is_admin === 1 ? '' : 'disabled'}>＋ ${esc(createLabel)}</button>
      </div>
      ${entry.loading ? '<div class="panel">加载中...</div>' : entry.error ? `<div class="panel">${esc(entry.error)}</div>` : table(headers, rows)}`
  }

  function bindResourceCreate(action, type) {
    app.querySelector(`[data-action="${action}"]`)?.addEventListener('click', () => {
      state.modal = { type, mode: 'create', item: null }
      render()
    })
  }

  function bindEditButtons(selector, type, cacheKey, dataName) {
    app.querySelectorAll(selector).forEach((el) => {
      el.addEventListener('click', () => {
        const id = Number(Object.values(el.dataset)[0])
        const item = (state.cache[cacheKey]?.data || []).find((r) => Number(r.id) === id)
        state.modal = { type, mode: 'edit', item: item || null }
        render()
      })
    })
  }

  function bindDeleteButtons(selector, cacheKey, handler) {
    app.querySelectorAll(selector).forEach((el) => {
      el.addEventListener('click', async () => {
        if (!confirm('确定删除？')) return
        const id = Number(Object.values(el.dataset)[0])
        try {
          await handler(id)
          invalidate(cacheKey)
          notify('已删除', 'success')
          render()
        } catch (err) {
          notify(getError(err, '删除失败'), 'error')
        }
      })
    })
  }

  function bindSimpleSwitch(selector, cacheKey, handler, prefixInvalidation = false) {
    app.querySelectorAll(selector).forEach((el) => {
      el.addEventListener('change', async () => {
        const id = Number(Object.values(el.dataset)[0])
        try {
          await handler(id, el.checked)
          if (prefixInvalidation) {
            Object.keys(state.cache).forEach((key) => key.startsWith(cacheKey) && delete state.cache[key])
          } else {
            invalidate(cacheKey)
          }
          notify('已更新', 'success')
          render()
        } catch (err) {
          notify(getError(err, '更新失败'), 'error')
          render()
        }
      })
    })
  }

  function renderPipelineForm() {
    const id = location.pathname.startsWith('/edit/') ? Number(location.pathname.split('/').pop()) : null
    const model = ensurePipelineForm(id)
    if (model.loading) return '<div class="panel">加载中...</div>'
    if (model.error) return `<div class="panel">${esc(model.error)} <button class="btn small" data-action="reload-pipeline-form">重试</button></div>`

    const data = model.data
    const pipeline = data.pipeline || {}
    const writer = data.writer || {}
    const delivery = data.delivery || {}
    const filters = data.filters || { all_categories: 1, categories_json: [], include_src_json: [] }
    const deliveryKind = model.deliveryKind || delivery.kind || 'email'
    const classes = model.options.pipeline_classes || []
    const metrics = getVisibleMetrics(model)
    const writerTypes = getWriterTypes(model)
    const sources = getVisibleSources(model)
    const cats = getVisibleCategories(model)

    return `
      <div class="page-head">
        <div><div class="page-title">${id ? '编辑推送' : '新建推送'}</div><div class="page-desc">按步骤设置资讯范围、筛选权重和投递方式</div></div>
      </div>
      <form id="pipeline-form">
        <div class="card">
          <div class="card-title">步骤 1：基础设置</div>
          <div class="grid two">
            <div class="field"><label>名称</label><input class="input" name="name" value="${attr(pipeline.name || '我的推送管线')}"></div>
            <div class="field"><label>推送类别</label><select class="select" name="pipeline_class_id" id="pipeline-class-select">${classes.map((c) => `<option value="${c.id}" ${Number(pipeline.pipeline_class_id) === Number(c.id) ? 'selected' : ''}>${esc(c.label_zh || c.key)} (${esc(c.key)})</option>`).join('')}</select></div>
          </div>
          <div class="grid two">
            <div class="field"><label>启用</label>${switchHtml(pipeline.enabled !== 0, 'name="enabled"')}</div>
            <div class="field"><label>星期限制</label>${renderWeekdayControl(model.weekdays)}</div>
          </div>
          <div class="field"><label>管线备注（可不填）</label><textarea class="textarea" name="description">${esc(pipeline.description || '')}</textarea></div>
        </div>

        <div class="card">
          <div class="card-title">步骤 2：选择想看的资讯</div>
          ${renderSourceTree(cats, sources, filters)}
        </div>

        <div class="card">
          <div class="card-title">步骤 3：每次看多少</div>
          <div class="grid three">
            <div class="field"><label>Writer 类型</label><select class="select" name="writer_type">${writerTypes.map((t) => `<option value="${attr(t)}" ${(writer.type || writerTypeForDelivery(deliveryKind, null, writerTypes)) === t ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
            <div class="field"><label>小时范围</label><input class="input" type="number" min="1" name="hours" value="${attr(writer.hours ?? 24)}"></div>
            <div class="field"><label>每来源上限</label><input class="input" type="number" min="1" name="per_source_cap" value="${attr(writer.per_source_cap ?? 3)}"></div>
          </div>
          <div class="field"><label>默认每类上限</label><input class="input" type="number" min="1" name="limit_default" value="${attr(normalizeLimitForForm(writer.limit_per_category).defaultValue)}"></div>
          <div class="grid two">
            <div>${renderRows('limit', normalizeLimitForForm(writer.limit_per_category).overrides, cats.map((c) => [c, c]), '每类单独上限', ['类别', '数量'])}</div>
            <div>${renderRows('weight', normalizeWeightsForForm(writer.weights_json, metrics), metrics.map((m) => [m.key, `${m.label_zh || m.key} (${m.key})`]), '维度权重', ['指标', '权重'])}</div>
          </div>
          ${renderRows('bonus', normalizeBonusForForm(writer.bonus_json, model.isGeneralNews ? undefined : { includeSuggestions: false }), sources.map((s) => [s.key, `${s.label_zh || s.key} (${s.key})`]), '来源加权（可选）', ['来源', '加分'])}
        </div>

        <div class="card">
          <div class="card-title">步骤 4：投递</div>
          <div class="field"><label>投递方式</label>
            <div class="actions">
              <label><input type="radio" name="delivery_kind" value="email" ${deliveryKind === 'email' ? 'checked' : ''}> 邮件</label>
              <label><input type="radio" name="delivery_kind" value="feishu" ${deliveryKind === 'feishu' ? 'checked' : ''}> 飞书</label>
            </div>
          </div>
          ${deliveryKind === 'feishu' ? renderFeishuDelivery(delivery, model.feishuChats || []) : renderEmailDelivery(delivery)}
        </div>

        <div class="step-actions">
          <button type="button" class="btn" data-action="cancel-pipeline">取消</button>
          <button type="submit" class="btn primary">${id ? '保存修改' : '创建推送'}</button>
        </div>
      </form>`
  }

  function ensurePipelineForm(id) {
    if (state.pipelineForm && state.pipelineForm.id === id) return state.pipelineForm
    const model = { id, loading: true, error: null, data: {}, options: {}, sources: [], deliveryKind: 'email', weekdays: [1, 2, 3, 4, 5, 6, 7], feishuChats: [] }
    state.pipelineForm = model
    Promise.all([
      get('/options').catch(() => ({})),
      get('/sources').catch(() => []),
      id ? get(`/pipelines/${id}`) : Promise.resolve(null)
    ])
      .then(([options, sources, detail]) => {
        model.options = sanitizeOptions(options)
        model.sources = Array.isArray(sources) ? sources : []
        model.data = detail || {
          pipeline: { enabled: 1, name: '我的推送管线', pipeline_class_id: model.options.pipeline_classes?.[0]?.id },
          filters: { all_categories: 1, categories_json: [], include_src_json: [] },
          writer: {
            type: 'info_html',
            hours: 24,
            limit_per_category: { default: 10 },
            per_source_cap: 3,
            weights_json: Object.fromEntries((model.options.metrics || FALLBACK_METRICS).map((m) => [m.key, m.default_weight ?? 0])),
            bonus_json: {}
          },
          delivery: { kind: 'email', email: state.user?.is_admin === 1 ? '' : state.user?.email || '' }
        }
        model.deliveryKind = model.data.delivery?.kind || 'email'
        model.weekdays = normalizeWeekdays(model.data.pipeline?.weekdays_json, id ? null : [1, 2, 3, 4, 5, 6, 7])
        model.isGeneralNews = getSelectedClass(model)?.key === 'general_news'
      })
      .catch((err) => {
        model.error = getError(err, '加载失败')
      })
      .finally(() => {
        model.loading = false
        render()
      })
    return model
  }

  function sanitizeOptions(data) {
    const metrics = Array.isArray(data.metrics) && data.metrics.length
      ? data.metrics.map((m, idx) => ({ key: String(m.key || '').trim(), label_zh: m.label_zh || m.key, default_weight: toNumber(m.default_weight), sort_order: toNumber(m.sort_order) ?? idx })).filter((m) => m.key)
      : FALLBACK_METRICS
    metrics.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0))
    return {
      categories: Array.isArray(data.categories) ? data.categories : [],
      delivery_kinds: Array.isArray(data.delivery_kinds) ? data.delivery_kinds : ['email', 'feishu'],
      metrics,
      pipeline_classes: Array.isArray(data.pipeline_classes) ? data.pipeline_classes : [],
      evaluators: Array.isArray(data.evaluators) ? data.evaluators : [],
      writer_types: Array.isArray(data.writer_types) && data.writer_types.length ? data.writer_types : ['info_html', 'feishu_md']
    }
  }

  function normalizeWeekdays(value, fallback) {
    if (value == null) return fallback === undefined ? null : fallback
    if (typeof value === 'string') {
      try {
        value = JSON.parse(value)
      } catch {
        return fallback === undefined ? null : fallback
      }
    }
    if (!Array.isArray(value)) return fallback === undefined ? null : fallback
    return value.map((n) => Number(n)).filter((n) => Number.isFinite(n) && n >= 1 && n <= 7).sort((a, b) => a - b)
  }

  function getSelectedClass(model) {
    const id = model.data?.pipeline?.pipeline_class_id
    return (model.options.pipeline_classes || []).find((c) => Number(c.id) === Number(id))
  }

  function getVisibleCategories(model) {
    const cls = getSelectedClass(model)
    const allowed = new Set(normalizeArray(cls?.categories || []))
    const all = []
    const push = (x) => {
      const v = String(x || '').trim()
      if (v && !all.includes(v)) all.push(v)
    }
    ;(model.options.categories || []).forEach(push)
    ;(model.sources || []).forEach((s) => push(s.category_key))
    ;(model.options.pipeline_classes || []).forEach((c) => (c.categories || []).forEach(push))
    return allowed.size ? all.filter((c) => allowed.has(c)) : all
  }

  function getVisibleSources(model) {
    const cats = new Set(getVisibleCategories(model))
    return (model.sources || []).filter((s) => !cats.size || cats.has(s.category_key))
  }

  function getVisibleMetrics(model) {
    const cls = getSelectedClass(model)
    const evaluatorKeys = new Set(normalizeArray(cls?.evaluators || []))
    if (!evaluatorKeys.size) return model.options.metrics || FALLBACK_METRICS
    const allowed = new Set()
    ;(model.options.evaluators || []).forEach((ev) => {
      if (evaluatorKeys.has(ev.key)) normalizeArray(ev.metrics || []).forEach((m) => allowed.add(m))
    })
    const filtered = (model.options.metrics || FALLBACK_METRICS).filter((m) => allowed.has(m.key))
    return filtered.length ? filtered : Array.from(allowed).map((key, idx) => ({ key, label_zh: key, default_weight: 1, sort_order: idx }))
  }

  function getWriterTypes(model) {
    const cls = getSelectedClass(model)
    const explicit = normalizeArray(cls?.writers || [])
    return explicit.length ? explicit : normalizeArray(model.options.writer_types || WRITER_OPTIONS.map((x) => x.value))
  }

  function writerTypeForDelivery(kind, fallback, allowed) {
    const allowedList = normalizeArray(allowed || [])
    if (fallback && (!allowedList.length || allowedList.includes(fallback))) return fallback
    const preferred = kind === 'feishu' ? 'feishu_md' : kind === 'email' ? 'info_html' : ''
    if (preferred && (!allowedList.length || allowedList.includes(preferred))) return preferred
    return allowedList[0] || preferred || 'info_html'
  }

  function normalizeLimitForForm(limit) {
    const result = { defaultValue: 10, overrides: [] }
    if (typeof limit === 'number') {
      result.defaultValue = limit
      return result
    }
    if (limit && typeof limit === 'object') {
      Object.entries(limit).forEach(([key, value]) => {
        const n = toNumber(value)
        if (n === undefined) return
        if (key === 'default') result.defaultValue = n
        else result.overrides.push({ key, value: n })
      })
    }
    return result
  }

  function normalizeWeightsForForm(weights, metrics) {
    const provided = weights && typeof weights === 'object' && !Array.isArray(weights) ? weights : {}
    const rows = []
    const seen = new Set()
    ;(metrics || FALLBACK_METRICS).forEach((m) => {
      const n = toNumber(provided[m.key])
      rows.push({ key: m.key, value: n !== undefined ? n : m.default_weight ?? 0 })
      seen.add(m.key)
    })
    Object.entries(provided).forEach(([key, value]) => {
      if (!seen.has(key)) rows.push({ key, value: toNumber(value) ?? 0 })
    })
    return rows
  }

  function normalizeBonusForForm(bonus, options = { includeSuggestions: true }) {
    const provided = bonus && typeof bonus === 'object' && !Array.isArray(bonus) ? bonus : {}
    const rows = []
    if (options.includeSuggestions) {
      ;[
        ['openai.research', 3],
        ['deepmind', 1],
        ['qbitai-zhiku', 2]
      ].forEach(([key, value]) => rows.push({ key, value: toNumber(provided[key]) ?? value }))
    }
    Object.entries(provided).forEach(([key, value]) => {
      if (!rows.some((r) => r.key === key)) rows.push({ key, value: toNumber(value) ?? 0 })
    })
    return rows
  }

  function renderWeekdayControl(days) {
    const selected = Array.isArray(days) ? days : []
    return `<div class="actions" id="weekday-control">
      <button type="button" class="btn small" data-weekday-preset="every">每天</button>
      <button type="button" class="btn small" data-weekday-preset="workday">工作日</button>
      <button type="button" class="btn small" data-weekday-preset="weekend">周末</button>
      <button type="button" class="btn small" data-weekday-preset="none">不按星期</button>
      ${[1, 2, 3, 4, 5, 6, 7].map((n) => `<label><input type="checkbox" name="weekday" value="${n}" ${selected.includes(n) ? 'checked' : ''}> 周${'一二三四五六日'[n - 1]}</label>`).join('')}
    </div>`
  }

  function renderSourceTree(categories, sources, filters) {
    const all = Number(filters?.all_categories ?? 1) === 1
    const catSet = new Set(filters?.categories_json || [])
    const srcSet = new Set(filters?.include_src_json || [])
    return `<div class="tree">
      <label class="switch"><input type="checkbox" id="all-sources" ${all ? 'checked' : ''}>全部类别/来源</label>
      ${categories.map((cat) => {
        const catSources = sources.filter((s) => s.category_key === cat)
        const catChecked = all || catSet.has(cat)
        const label = catSources.find((s) => s.category_label)?.category_label || cat
        return `<div class="tree-node">
          <label class="switch"><input type="checkbox" data-cat="${attr(cat)}" ${catChecked ? 'checked' : ''}>${esc(label)} (${esc(cat)})</label>
          <div class="tree-children">
            ${catSources.map((s) => `<label><input type="checkbox" data-source="${attr(s.key)}" data-source-cat="${attr(cat)}" ${all || catChecked || srcSet.has(s.key) ? 'checked' : ''}> ${esc(s.label_zh || s.key)} (${esc(s.key)})</label>`).join('')}
          </div>
        </div>`
      }).join('')}
    </div>`
  }

  function renderRows(type, rows, options, title, headers) {
    const body = (rows && rows.length ? rows : [{ key: '', value: '' }]).map((row) => renderConfigRow(type, row, options)).join('')
    return `<div class="field"><label>${esc(title)}</label><div data-row-list="${type}">${body}</div><button type="button" class="btn small" data-add-row="${type}">＋ 添加</button></div>`
  }

  function renderConfigRow(type, row, options) {
    return `<div class="form-row" data-row="${type}">
      <select class="select" data-row-key>${options.map(([value, label]) => `<option value="${attr(value)}" ${row.key === value || row.category === value || row.metric === value || row.source === value ? 'selected' : ''}>${esc(label)}</option>`).join('')}<option value="" ${!row.key && !row.category && !row.metric && !row.source ? 'selected' : ''}>请选择</option></select>
      <input class="input" type="number" step="0.01" data-row-value value="${attr(row.value ?? row.limit ?? row.weight ?? row.bonus ?? '')}">
      <button type="button" class="btn danger icon-btn" data-remove-row>×</button>
    </div>`
  }

  function renderEmailDelivery(delivery) {
    const locked = state.user?.is_admin !== 1 && state.user?.email
    return `<div class="field"><label>收件邮箱</label><input class="input" name="email" value="${attr(locked ? state.user.email : delivery.email || '')}" ${locked ? 'readonly' : ''} required>${locked ? '<small>非管理员仅可使用当前登录邮箱</small>' : ''}</div>`
  }

  function renderFeishuDelivery(delivery, chats) {
    const sendAll = Number(delivery.to_all_chat ?? 1) === 1
    return `
      <div class="grid two">
        <div class="field"><label>App ID</label><input class="input" name="app_id" value="${attr(delivery.app_id || '')}"></div>
        <div class="field"><label>App Secret</label><input class="input" type="password" name="app_secret" value="${attr(delivery.app_secret || '')}"></div>
      </div>
      <div class="field"><label>群发到所有</label><div class="actions"><label><input type="radio" name="to_all_chat" value="1" ${sendAll ? 'checked' : ''}> 是</label><label><input type="radio" name="to_all_chat" value="0" ${!sendAll ? 'checked' : ''}> 否</label></div></div>
      ${sendAll ? '' : `<div class="field"><label>群聊</label><input class="input" name="chat_id" value="${attr(delivery.chat_id || '')}" placeholder="请从下方表格选择群聊"><button type="button" class="btn" data-action="fetch-feishu-chats" style="margin-top:8px">获取机器人所在群</button></div>`}
      ${chats.length ? table([{ label: '群名称' }, { label: 'Chat ID' }, { label: '成员数' }], chats.map((c) => `<tr data-chat-id="${attr(c.chat_id)}"><td>${esc(c.name || c.chat_id)}<div class="muted">${esc(c.description || '')}</div></td><td class="pre">${esc(c.chat_id)}</td><td>${c.member_count ?? '—'}</td></tr>`), '未获取到群信息', 'compact') : ''}
      <div class="field"><label>卡片标题</label><input class="input" name="title_tpl" value="${attr(delivery.title_tpl || '情报鸭资讯')}"></div>`
  }

  function bindPipelineForm() {
    app.querySelector('[data-action="reload-pipeline-form"]')?.addEventListener('click', () => {
      state.pipelineForm = null
      render()
    })
    const model = state.pipelineForm
    if (!model || model.loading || model.error) return
    app.querySelector('#pipeline-class-select')?.addEventListener('change', (e) => {
      model.data.pipeline = { ...(model.data.pipeline || {}), pipeline_class_id: Number(e.currentTarget.value) }
      model.isGeneralNews = getSelectedClass(model)?.key === 'general_news'
      render()
    })
    app.querySelectorAll('input[name="delivery_kind"]').forEach((el) => {
      el.addEventListener('change', () => {
        model.deliveryKind = el.value
        model.data.delivery = { ...(model.data.delivery || {}), kind: el.value }
        render()
      })
    })
    app.querySelectorAll('[data-weekday-preset]').forEach((el) => {
      el.addEventListener('click', () => {
        model.weekdays = WEEKDAY_PRESETS[el.dataset.weekdayPreset]
        render()
      })
    })
    app.querySelectorAll('input[name="weekday"]').forEach((el) => {
      el.addEventListener('change', () => {
        model.weekdays = Array.from(document.querySelectorAll('input[name="weekday"]:checked')).map((x) => Number(x.value))
      })
    })
    app.querySelector('#all-sources')?.addEventListener('change', (e) => {
      app.querySelectorAll('[data-cat],[data-source]').forEach((el) => (el.checked = e.currentTarget.checked))
    })
    app.querySelectorAll('[data-cat]').forEach((el) => {
      el.addEventListener('change', () => {
        app.querySelectorAll(`[data-source-cat="${CSS.escape(el.dataset.cat)}"]`).forEach((src) => (src.checked = el.checked))
      })
    })
    app.querySelectorAll('[data-add-row]').forEach((el) => {
      el.addEventListener('click', () => {
        const type = el.dataset.addRow
        const list = app.querySelector(`[data-row-list="${type}"]`)
        const options = getRowOptions(type, model)
        list.insertAdjacentHTML('beforeend', renderConfigRow(type, {}, options))
        bindPipelineForm()
      })
    })
    app.querySelectorAll('[data-remove-row]').forEach((el) => el.addEventListener('click', () => el.closest('[data-row]')?.remove()))
    app.querySelector('[data-action="cancel-pipeline"]')?.addEventListener('click', () => nav('/'))
    app.querySelector('[data-action="fetch-feishu-chats"]')?.addEventListener('click', fetchFeishuChats)
    app.querySelectorAll('[data-chat-id]').forEach((row) => {
      row.addEventListener('click', () => {
        const input = app.querySelector('input[name="chat_id"]')
        if (input) input.value = row.dataset.chatId
      })
    })
    app.querySelector('#pipeline-form')?.addEventListener('submit', savePipeline)
  }

  function getRowOptions(type, model) {
    if (type === 'limit') return getVisibleCategories(model).map((c) => [c, c])
    if (type === 'weight') return getVisibleMetrics(model).map((m) => [m.key, `${m.label_zh || m.key} (${m.key})`])
    return getVisibleSources(model).map((s) => [s.key, `${s.label_zh || s.key} (${s.key})`])
  }

  async function fetchFeishuChats() {
    const form = document.getElementById('pipeline-form')
    const appId = fieldValue(form, 'app_id').trim()
    const appSecret = fieldValue(form, 'app_secret').trim()
    if (!appId || !appSecret) return notify('请先填写 App ID 和 App Secret', 'error')
    try {
      const data = await post('/feishu/chats', { app_id: appId, app_secret: appSecret })
      state.pipelineForm.feishuChats = Array.isArray(data?.items) ? data.items : []
      notify(state.pipelineForm.feishuChats.length ? '已获取群聊' : '未获取到群信息', 'success')
      render()
    } catch (err) {
      notify(getError(err, '获取群信息失败，请检查凭证'), 'error')
    }
  }

  function collectRows(type) {
    return Array.from(document.querySelectorAll(`[data-row="${type}"]`)).map((row) => ({
      key: row.querySelector('[data-row-key]')?.value.trim(),
      value: toNumber(row.querySelector('[data-row-value]')?.value)
    })).filter((r) => r.key && r.value !== undefined)
  }

  function collectFilters(model) {
    const all = document.getElementById('all-sources')?.checked
    if (all) return { all_categories: 1, categories_json: [], include_src_json: [] }
    const categories = Array.from(document.querySelectorAll('[data-cat]:checked')).map((el) => el.dataset.cat)
    const categorySet = new Set(categories)
    const include = Array.from(document.querySelectorAll('[data-source]:checked'))
      .filter((el) => !categorySet.has(el.dataset.sourceCat))
      .map((el) => el.dataset.source)
    return { all_categories: 0, categories_json: categories, include_src_json: include }
  }

  function buildRecord(rows) {
    const obj = {}
    rows.forEach((r) => {
      if (r.key && r.value !== undefined) obj[r.key] = r.value
    })
    return Object.keys(obj).length ? obj : undefined
  }

  async function savePipeline(event) {
    event.preventDefault()
    const form = event.currentTarget
    const model = state.pipelineForm
    const id = model.id
    const values = formDataObject(form)
    const basePipeline = id ? { ...(model.data.pipeline || {}) } : {}
    const classId = toNumber(values.pipeline_class_id)
    const weekdays = model.weekdays === null ? null : normalizeWeekdays(model.weekdays, [])
    const pipeline = {
      ...basePipeline,
      name: String(values.name || '').trim() || '我的推送管线',
      pipeline_class_id: classId,
      enabled: fieldValue(form, 'enabled') ? 1 : 0,
      weekdays_json: weekdays,
      description: String(values.description || '').trim()
    }
    const deliveryKind = String(values.delivery_kind || model.deliveryKind || 'email')
    const writerBase = id ? { ...(model.data.writer || {}) } : {}
    const limitMap = { default: Math.floor(toNumber(values.limit_default) || 10) }
    collectRows('limit').forEach((r) => {
      limitMap[r.key] = Math.floor(r.value)
    })
    const writerTypes = getWriterTypes(model)
    const writer = {
      ...writerBase,
      type: writerTypeForDelivery(deliveryKind, String(values.writer_type || ''), writerTypes),
      hours: toNumber(values.hours) || 24,
      limit_per_category: limitMap,
      per_source_cap: toNumber(values.per_source_cap) || 3,
      weights_json: buildRecord(collectRows('weight')) || {},
      bonus_json: buildRecord(collectRows('bonus')) || {}
    }
    delete writer.weights_entries
    delete writer.bonus_entries

    let delivery = { ...(id ? model.data.delivery || {} : {}) }
    if (deliveryKind === 'email') {
      const lockedEmail = state.user?.is_admin === 1 ? '' : state.user?.email
      delivery = {
        kind: 'email',
        email: lockedEmail || String(values.email || '').trim(),
        subject_tpl: `情报鸭${Math.round(writer.hours || 24)}小时精选`
      }
    } else {
      delivery = {
        kind: 'feishu',
        app_id: String(values.app_id || '').trim(),
        app_secret: String(values.app_secret || '').trim(),
        to_all_chat: Number(values.to_all_chat ?? 1),
        chat_id: String(values.chat_id || '').trim() || undefined,
        title_tpl: String(values.title_tpl || '').trim() || '情报鸭资讯'
      }
    }
    const payload = {
      pipeline,
      filters: collectFilters(model),
      writer,
      delivery
    }
    try {
      if (id) {
        await put(`/pipelines/${id}`, payload)
        model.data = await get(`/pipelines/${id}`)
        notify('已更新', 'success')
      } else {
        await post('/pipelines', payload)
        notify('已创建', 'success')
        state.pipelineForm = null
        invalidate('pipelines')
        nav('/')
        return
      }
      invalidate('pipelines')
      render()
    } catch (err) {
      notify(getError(err, '保存失败'), 'error')
    }
  }

  function renderUnsubscribe() {
    const params = routeParams()
    const key = `unsubscribe:${params.toString()}`
    const entry = ensure(key, () =>
      get('/unsubscribe', {
        email: params.get('email') || undefined,
        pipeline_id: params.get('pipeline_id') || undefined,
        reason: params.get('reason') || undefined
      })
    )
    return `<div style="min-height:100vh;padding:32px;background:var(--bg)">
      <div class="card" style="max-width:720px;margin:40px auto">
        <div class="page-title">退订结果</div>
        ${
          entry.loading
            ? '<p class="muted">正在处理退订...</p>'
            : entry.error
            ? `<p style="color:var(--danger)">${esc(entry.error)}</p>`
            : `<p>${entry.data?.ok ? '已完成退订。' : '退订请求已处理。'}</p><div class="muted">邮箱：${esc(entry.data?.email || params.get('email') || '')}</div>${entry.data?.pipeline_name ? `<div class="muted">推送：${esc(entry.data.pipeline_name)}</div>` : ''}`
        }
        <div class="actions" style="margin-top:18px"><button class="btn primary" data-nav-home>返回管理页</button></div>
      </div>
    </div>`
  }

  function bindUnsubscribe() {
    app.querySelector('[data-nav-home]')?.addEventListener('click', () => nav('/'))
  }

  function renderGlobalModal() {
    if (!state.modal) return ''
    const { type } = state.modal
    if (type === 'info-detail') return renderInfoDetailModal(state.modal.detail)
    if (type === 'info-review') return renderInfoReviewModal(state.modal.review)
    if (type === 'user-detail') return renderUserDetailModal(state.modal.data)
    if (['category', 'source', 'metric', 'evaluator', 'pipelineClass'].includes(type)) return renderEditModal(state.modal)
    return ''
  }

  function renderInfoDetailModal(d) {
    return `<div class="modal-backdrop"><div class="modal wide">
      <div class="modal-head"><div class="modal-title">资讯详情</div><button class="btn icon-btn" data-close-modal>×</button></div>
      <div class="modal-body">
        <h3>${esc(d.title)}</h3>
        <p><a href="${attr(d.link)}" target="_blank" rel="noreferrer">${esc(d.link)}</a></p>
        <div class="grid two">
          <div>${tag(d.source_label || d.source || '—')}</div>
          <div>${d.category ? tag(d.category_label || d.category, 'gray') : '—'}</div>
        </div>
        <p class="muted">发布时间：${esc(formatDate(d.publish))}</p>
        ${d.store_link ? `<p>商店链接：<a href="${attr(d.store_link)}" target="_blank">${esc(d.store_link)}</a></p>` : ''}
        ${d.creator ? `<p>作者/厂商：${esc(d.creator)}</p>` : ''}
        <div class="pre">${esc(d.detail || '')}</div>
      </div>
    </div></div>`
  }

  function renderInfoReviewModal(r) {
    return `<div class="modal-backdrop"><div class="modal wide">
      <div class="modal-head"><div class="modal-title">AI 评价</div><button class="btn icon-btn" data-close-modal>×</button></div>
      <div class="modal-body">
        <div style="margin-bottom:12px">最终评分：${scoreTag(r.final_score)}</div>
        ${r.available_evaluators?.length ? `<div class="field"><label>评估器</label><select class="select" id="review-evaluator">${r.available_evaluators.map((ev) => `<option value="${attr(ev.key)}" ${ev.key === r.evaluator_key ? 'selected' : ''}>${esc(ev.label_zh || ev.key)}</option>`).join('')}</select></div>` : ''}
        ${table([{ label: '指标' }, { label: '分数' }], (r.scores || []).map((s) => `<tr><td>${esc(s.metric_label || s.metric_key)}</td><td>${scoreTag(s.score)}</td></tr>`), '暂无指标', 'compact')}
        <h4>一句话摘要</h4><div class="pre">${esc(r.ai_summary || '')}</div>
        <h4>长摘要</h4><div class="pre">${esc(r.ai_summary_long || '')}</div>
        <h4>评价</h4><div class="pre">${esc(r.ai_comment || '')}</div>
        <div class="tag-row">${(r.ai_key_concepts || []).map((x) => tag(x, 'gray')).join('')}</div>
      </div>
    </div></div>`
  }

  function renderUserDetailModal(data) {
    const u = data.user || {}
    const rows = (data.pipelines || []).map((p) => `<tr><td>${p.id}</td><td>${esc(p.name)}</td><td>${tag(p.delivery_kind || '未配置')}</td><td>${p.debug_enabled === 1 ? tag('ON', 'orange') : tag('OFF', 'gray')}</td></tr>`)
    return `<div class="modal-backdrop"><div class="drawer">
      <div class="modal-head"><div class="modal-title">用户详情</div><button class="btn icon-btn" data-close-modal>×</button></div>
      <div class="modal-body">
        <h3>${esc(u.name)} ${u.is_admin === 1 ? tag('管理员') : tag('普通用户', 'gray')}</h3>
        <p>${esc(u.email)}</p>
        <p class="muted">创建：${esc(formatDate(u.created_at))}；最近登录：${esc(formatDate(u.last_login_at))}</p>
        ${table([{ label: 'ID' }, { label: '名称' }, { label: '投递' }, { label: 'Debug' }], rows, '暂无推送', 'compact')}
      </div>
    </div></div>`
  }

  function renderEditModal(modal) {
    const item = modal.item || {}
    const isEdit = modal.mode === 'edit'
    const titleMap = {
      category: ['类别', '/categories'],
      source: ['来源', '/sources'],
      metric: ['指标', '/ai-metrics'],
      evaluator: ['评估器', '/evaluators'],
      pipelineClass: ['推送类别', '/pipeline-classes']
    }
    return `<div class="modal-backdrop"><div class="modal wide">
      <div class="modal-head"><div class="modal-title">${isEdit ? '编辑' : '新建'}${titleMap[modal.type][0]}</div><button class="btn icon-btn" data-close-modal>×</button></div>
      <form id="edit-modal-form">
        <div class="modal-body">${renderModalFields(modal.type, item)}</div>
        <div class="modal-foot"><button type="button" class="btn" data-close-modal>取消</button><button type="submit" class="btn primary">保存</button></div>
      </form>
    </div></div>`
  }

  function renderModalFields(type, item) {
    if (type === 'category') {
      return `<div class="grid two"><div class="field"><label>Key</label><input class="input" name="key" value="${attr(item.key || '')}" required></div><div class="field"><label>名称</label><input class="input" name="label_zh" value="${attr(item.label_zh || '')}" required></div></div><div class="actions">${switchField('enabled', '启用', item.enabled !== 0)}${switchField('allow_parallel', '允许并行抓取', item.allow_parallel === 1)}</div>`
    }
    if (type === 'source') {
      const cats = state.cache.categories?.data || []
      return `<div class="grid two"><div class="field"><label>Key</label><input class="input" name="key" value="${attr(item.key || '')}" required></div><div class="field"><label>名称</label><input class="input" name="label_zh" value="${attr(item.label_zh || '')}" required></div></div><div class="field"><label>所属类别</label><select class="select" name="category_key">${cats.map((c) => `<option value="${attr(c.key)}" ${item.category_key === c.key ? 'selected' : ''}>${esc(c.label_zh || c.key)} (${esc(c.key)})</option>`).join('')}</select></div><div class="field"><label>脚本路径</label><input class="input" name="script_path" value="${attr(item.script_path || '')}" required></div><div class="field"><label>地址列表（每行一个）</label><textarea class="textarea" name="addresses">${esc((item.addresses || []).join('\n'))}</textarea></div>${switchField('enabled', '启用', item.enabled !== 0)}`
    }
    if (type === 'metric') {
      return `<div class="grid two"><div class="field"><label>Key</label><input class="input" name="key" value="${attr(item.key || '')}" ${item.id ? 'readonly' : ''} required></div><div class="field"><label>名称</label><input class="input" name="label_zh" value="${attr(item.label_zh || '')}" required></div></div><div class="field"><label>评分提示</label><textarea class="textarea" name="rate_guide_zh">${esc(item.rate_guide_zh || '')}</textarea></div><div class="grid two"><div class="field"><label>默认权重</label><input class="input" type="number" step="0.01" name="default_weight" value="${attr(item.default_weight ?? '')}"></div><div class="field"><label>排序</label><input class="input" type="number" name="sort_order" value="${attr(item.sort_order ?? 0)}"></div></div>${switchField('active', '启用', item.active !== 0)}`
    }
    if (type === 'evaluator') {
      const metrics = state.cache.aiMetrics?.data || []
      return `<div class="grid two"><div class="field"><label>Key</label><input class="input" name="key" value="${attr(item.key || '')}" ${item.id ? 'readonly' : ''} required></div><div class="field"><label>名称</label><input class="input" name="label_zh" value="${attr(item.label_zh || '')}" required></div></div><div class="field"><label>描述</label><textarea class="textarea" name="description">${esc(item.description || '')}</textarea></div><div class="field"><label>Prompt</label><textarea class="textarea" name="prompt" style="min-height:160px">${esc(item.prompt || '')}</textarea></div>${multiSelectField('metrics', '允许的指标', metrics.map((m) => [m.key, `${m.label_zh || m.key} (${m.key})`]), item.metrics || [])}${visibilityFields(item)}${switchField('active', '启用', item.active !== 0)}`
    }
    const cats = state.cache.categories?.data || []
    const evs = state.cache.evaluators?.data || []
    return `<div class="grid two"><div class="field"><label>Key</label><input class="input" name="key" value="${attr(item.key || '')}" ${item.id ? 'readonly' : ''} required></div><div class="field"><label>名称</label><input class="input" name="label_zh" value="${attr(item.label_zh || '')}" required></div></div><div class="field"><label>描述</label><textarea class="textarea" name="description">${esc(item.description || '')}</textarea></div>${switchField('enabled', '启用', item.enabled !== 0)}${visibilityFields(item)}${multiSelectField('categories', '允许来源类别', cats.map((c) => [c.key, `${c.label_zh || c.key} (${c.key})`]), item.categories || [])}${multiSelectField('evaluators', '允许的评估器', evs.map((e) => [e.key, `${e.label_zh || e.key} (${e.key})`]), item.evaluators || [])}${multiSelectField('writers', '允许 Writer 类型', WRITER_OPTIONS.map((x) => [x.value, x.label]), item.writers || [])}`
  }

  function switchField(name, label, checked) {
    return `<label class="switch"><input type="checkbox" name="${name}" ${checked ? 'checked' : ''}>${esc(label)}</label>`
  }

  function multiSelectField(name, label, options, selected) {
    const set = new Set(selected || [])
    return `<div class="field"><label>${esc(label)}</label><select class="select" name="${name}" multiple size="${Math.min(8, Math.max(3, options.length))}">${options.map(([value, text]) => `<option value="${attr(value)}" ${set.has(value) ? 'selected' : ''}>${esc(text)}</option>`).join('')}</select></div>`
  }

  function visibilityFields(item) {
    const whitelist = item.whitelist_user_ids || (item.whitelist_users || []).map((u) => u.id)
    return `<div class="grid two"><div class="field"><label>可见性</label><select class="select" name="visibility"><option value="public" ${item.visibility !== 'restricted' ? 'selected' : ''}>公开</option><option value="restricted" ${item.visibility === 'restricted' ? 'selected' : ''}>私有</option></select></div><div class="field"><label>白名单用户 ID（逗号分隔）</label><input class="input" name="whitelist_user_ids" value="${attr((whitelist || []).join(','))}"></div></div>`
  }

  function bindGlobalModal() {
    app.querySelectorAll('[data-close-modal]').forEach((el) => el.addEventListener('click', () => {
      state.modal = null
      render()
    }))
    app.querySelector('#review-evaluator')?.addEventListener('change', (e) => openInfoReview(state.modal.id, e.currentTarget.value))
    app.querySelector('#edit-modal-form')?.addEventListener('submit', saveEditModal)
  }

  async function saveEditModal(event) {
    event.preventDefault()
    const modal = state.modal
    const form = event.currentTarget
    const data = formDataObject(form)
    const isEdit = modal.mode === 'edit'
    const id = modal.item?.id
    try {
      if (modal.type === 'category') {
        const payload = { key: data.key, label_zh: data.label_zh, enabled: boolNum(fieldValue(form, 'enabled')), allow_parallel: boolNum(fieldValue(form, 'allow_parallel')) }
        isEdit ? await put(`/categories/${id}`, payload) : await post('/categories', payload)
        invalidate('categories')
      } else if (modal.type === 'source') {
        const payload = { key: data.key, label_zh: data.label_zh, category_key: data.category_key, script_path: data.script_path, addresses: String(data.addresses || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean), enabled: boolNum(fieldValue(form, 'enabled')) }
        isEdit ? await put(`/sources/${id}`, payload) : await post('/sources', payload)
        invalidate('sources')
      } else if (modal.type === 'metric') {
        const payload = { key: data.key, label_zh: data.label_zh, rate_guide_zh: data.rate_guide_zh || null, default_weight: toNumber(data.default_weight) ?? null, sort_order: toNumber(data.sort_order) ?? 0, active: boolNum(fieldValue(form, 'active')) }
        isEdit ? await put(`/ai-metrics/${id}`, payload) : await post('/ai-metrics', payload)
        invalidate('aiMetrics')
      } else if (modal.type === 'evaluator') {
        const payload = { key: data.key, label_zh: data.label_zh, description: data.description || null, prompt: data.prompt || null, active: boolNum(fieldValue(form, 'active')), metrics: selectedMulti(form, 'metrics'), visibility: data.visibility || 'public', whitelist_user_ids: parseIdList(data.whitelist_user_ids) }
        isEdit ? await put(`/evaluators/${id}`, payload) : await post('/evaluators', payload)
        invalidate('evaluators')
      } else if (modal.type === 'pipelineClass') {
        const payload = { key: data.key, label_zh: data.label_zh, description: data.description || null, enabled: boolNum(fieldValue(form, 'enabled')), visibility: data.visibility || 'public', whitelist_user_ids: parseIdList(data.whitelist_user_ids), categories: selectedMulti(form, 'categories'), evaluators: selectedMulti(form, 'evaluators'), writers: selectedMulti(form, 'writers') }
        isEdit ? await put(`/pipeline-classes/${id}`, payload) : await post('/pipeline-classes', payload)
        invalidate('pipelineClasses')
      }
      state.modal = null
      notify('已保存', 'success')
      render()
    } catch (err) {
      notify(getError(err, '保存失败'), 'error')
    }
  }

  function selectedMulti(form, name) {
    const el = form.elements[name]
    if (!el) return []
    return Array.from(el.selectedOptions || []).map((o) => o.value)
  }

  function parseIdList(value) {
    return String(value || '').split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n > 0)
  }

  refreshSession()
})()
