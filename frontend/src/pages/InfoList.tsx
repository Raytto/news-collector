import { useEffect, useMemo, useState } from 'react'
import {
  Button,
  Checkbox,
  Descriptions,
  Input,
  Modal,
  Popover,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
  theme,
  message
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { FilterOutlined, SearchOutlined } from '@ant-design/icons'
import {
  fetchCategories,
  fetchInfoDetail,
  fetchInfoReview,
  fetchInfos,
  fetchSources,
  type CategoryItem,
  type InfoDetail,
  type InfoListItem,
  type InfoReview,
  type InfoReviewEvaluator,
  type SourceItem
} from '../api'

const { Search } = Input
const PAGE_SIZE_DEFAULT = 20
const SEARCH_FIELD_OPTIONS = [
  { label: '标题', value: 'title', hint: '匹配资讯标题' },
  { label: '链接', value: 'link', hint: 'URL 或域名' },
  { label: '正文 detail', value: 'detail', hint: '正文内容全文' },
  { label: 'AI 摘要', value: 'ai_summary', hint: 'AI 一句话摘要' },
  { label: 'AI 长摘要', value: 'ai_summary_long', hint: 'AI 扩展摘要' },
  { label: 'AI 评价', value: 'ai_comment', hint: 'AI 评语/观点' },
  { label: 'AI 关键概念', value: 'ai_key_concepts', hint: 'AI 提取的关键词' }
]
const DEFAULT_SEARCH_FIELDS: string[] = SEARCH_FIELD_OPTIONS.map((item) => item.value)

function getErrorMessage(err: unknown): string {
  if (err && typeof err === 'object') {
    const anyErr = err as { response?: { data?: { detail?: string } }; message?: string }
    const detail = anyErr?.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (typeof anyErr?.message === 'string' && anyErr.message) return anyErr.message
  }
  return '操作失败'
}

function scoreTagColor(score: number | null | undefined): string {
  if (typeof score !== 'number' || Number.isNaN(score)) return 'default'
  if (score >= 85) return 'green'
  if (score >= 70) return 'blue'
  if (score >= 50) return 'orange'
  return 'red'
}

export default function InfoList() {
  const { token } = theme.useToken()
  const [list, setList] = useState<InfoListItem[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(PAGE_SIZE_DEFAULT)
  const [total, setTotal] = useState(0)
  const [category, setCategory] = useState<string | null>(null)
  const [source, setSource] = useState<string | null>(null)
  const [keyword, setKeyword] = useState<string>('')
  const [searchInput, setSearchInput] = useState<string>('')
  const [searchFields, setSearchFields] = useState<string[]>(() => [...DEFAULT_SEARCH_FIELDS])
  const [categories, setCategories] = useState<CategoryItem[]>([])
  const [sources, setSources] = useState<SourceItem[]>([])
  const [detailVisible, setDetailVisible] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailData, setDetailData] = useState<InfoDetail | null>(null)
  const [reviewVisible, setReviewVisible] = useState(false)
  const [reviewLoading, setReviewLoading] = useState(false)
  const [reviewData, setReviewData] = useState<InfoReview | null>(null)
  const [currentInfoId, setCurrentInfoId] = useState<number | null>(null)
  const [reviewEvaluatorKey, setReviewEvaluatorKey] = useState<string | null>(null)
  const [reviewEvaluators, setReviewEvaluators] = useState<InfoReviewEvaluator[]>([])

  const appliedSearchFields = useMemo(
    () => (searchFields.length > 0 ? searchFields : DEFAULT_SEARCH_FIELDS),
    [searchFields]
  )

  const hasCustomSearchScope = useMemo(() => {
    const defaultSet = new Set(DEFAULT_SEARCH_FIELDS)
    if (appliedSearchFields.length !== DEFAULT_SEARCH_FIELDS.length) return true
    return appliedSearchFields.some((field) => !defaultSet.has(field))
  }, [appliedSearchFields])

  useEffect(() => {
    setSearchInput(keyword)
  }, [keyword])

  const handleSearchFieldChange = (values: any) => {
    const next = Array.isArray(values)
      ? values
          .map((item) => (item == null ? '' : String(item)))
          .map((item) => item.trim())
          .filter((item) => item)
      : []
    setSearchFields(next)
    setPage(1)
  }

  const searchScopeContent = (
    <Space direction="vertical" size="small">
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        选择要匹配的字段（为空时自动使用默认：标题+链接）
      </Typography.Text>
      <Checkbox.Group value={searchFields} onChange={handleSearchFieldChange}>
        <Space direction="vertical">
          {SEARCH_FIELD_OPTIONS.map((option) => (
            <Checkbox key={option.value} value={option.value}>
              <Space direction="vertical" size={2}>
                <span>{option.label}</span>
                {option.hint ? (
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {option.hint}
                  </Typography.Text>
                ) : null}
              </Space>
            </Checkbox>
          ))}
        </Space>
      </Checkbox.Group>
      <Space size="small">
        <Button
          size="small"
          onClick={() => handleSearchFieldChange(SEARCH_FIELD_OPTIONS.map((opt) => opt.value))}
        >
          全选
        </Button>
        <Button
          size="small"
          type="link"
          onClick={() => handleSearchFieldChange([...DEFAULT_SEARCH_FIELDS])}
        >
          恢复默认
        </Button>
      </Space>
    </Space>
  )

  useEffect(() => {
    const loadFilters = async () => {
      try {
        const [cats, srcs] = await Promise.all([fetchCategories(), fetchSources()])
        setCategories(cats)
        setSources(srcs)
      } catch (err) {
        message.error(getErrorMessage(err))
      }
    }
    loadFilters()
  }, [])

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      try {
        const data = await fetchInfos({
          page,
          pageSize,
          category: category || undefined,
          source: source || undefined,
          q: keyword || undefined,
          searchFields: appliedSearchFields
        })
        setList(data.items)
        setTotal(data.total)
      } catch (err) {
        message.error(getErrorMessage(err))
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [page, pageSize, category, source, keyword, appliedSearchFields])

  const handleKeywordSearch = (rawValue: string) => {
    const next = rawValue.trim()
    setPage(1)
    setKeyword(next)
    setSearchInput(next)
  }

  const categoryOptions = useMemo(
    () => categories.map((item) => ({ value: item.key, label: `${item.label_zh} (${item.key})` })),
    [categories]
  )
  const sourceOptions = useMemo(
    () => sources.map((item) => ({ value: item.key, label: `${item.label_zh} (${item.key})` })),
    [sources]
  )

  const openDetail = async (infoId: number) => {
    setCurrentInfoId(infoId)
    setDetailVisible(true)
    setDetailLoading(true)
    try {
      const data = await fetchInfoDetail(infoId)
      setDetailData(data)
    } catch (err) {
      message.error(getErrorMessage(err))
      setDetailVisible(false)
    } finally {
      setDetailLoading(false)
    }
  }

  const loadReview = async (
    infoId: number,
    evaluatorKey?: string | null,
    options?: { autoSelectWithResult?: boolean }
  ) => {
    setReviewLoading(true)
    try {
      let data = await fetchInfoReview(infoId, evaluatorKey)
      let nextEvaluatorKey = data.evaluator_key || evaluatorKey || null
      let nextEvaluators = Array.isArray(data.available_evaluators) ? data.available_evaluators : []

      if (options?.autoSelectWithResult && !data.has_review && nextEvaluators.length > 0) {
        const candidateKeys = nextEvaluators
          .map((item) => item.key)
          .filter((key): key is string => !!key && key !== nextEvaluatorKey)
        for (const key of candidateKeys) {
          try {
            const fallbackData = await fetchInfoReview(infoId, key)
            if (fallbackData.has_review) {
              data = fallbackData
              nextEvaluatorKey = fallbackData.evaluator_key || key || null
              nextEvaluators = Array.isArray(fallbackData.available_evaluators)
                ? fallbackData.available_evaluators
                : nextEvaluators
              break
            }
          } catch (fallbackErr) {
            message.error(getErrorMessage(fallbackErr))
          }
        }
      }

      setReviewData(data)
      setReviewEvaluatorKey(nextEvaluatorKey)
      setReviewEvaluators(nextEvaluators)
    } catch (err) {
      message.error(getErrorMessage(err))
      if (!reviewVisible) {
        setReviewVisible(false)
      }
    } finally {
      setReviewLoading(false)
    }
  }

  const openReview = async (infoId: number) => {
    setCurrentInfoId(infoId)
    setReviewVisible(true)
    setReviewData(null)
    setReviewEvaluatorKey(null)
    setReviewEvaluators([])
    await loadReview(infoId, null, { autoSelectWithResult: true })
  }

  const handleEvaluatorChange = async (value: string) => {
    if (!currentInfoId) return
    setReviewEvaluatorKey(value)
    await loadReview(currentInfoId, value)
  }

  const columns: ColumnsType<InfoListItem> = [
    { title: 'ID', dataIndex: 'id', width: 80 },
    {
      title: '标题',
      dataIndex: 'title',
      render: (value: string, record) => (
        <Typography.Link href={record.link} target="_blank" rel="noreferrer">
          {value}
        </Typography.Link>
      )
    },
    {
      title: '来源',
      dataIndex: 'source_label',
      render: (_: unknown, record) => (
        <Tag color="blue">{record.source_label || record.source}</Tag>
      )
    },
    {
      title: '分类',
      dataIndex: 'category_label',
      render: (_: unknown, record) =>
        record.category ? <Tag>{record.category_label || record.category}</Tag> : '—'
    },
    { title: '发布时间', dataIndex: 'publish', width: 160 },
    {
      title: 'AI评分',
      dataIndex: 'final_score',
      width: 120,
      render: (_: unknown, record) => {
        const value = record.final_score
        const count = record.review_count ?? 0
        if (typeof value === 'number' && !Number.isNaN(value) && count > 0) {
          return (
            <Space size={4}>
              <Tag color={scoreTagColor(value)}>{value.toFixed(1)}</Tag>
              {count > 1 ? (
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  平均（{count}）
                </Typography.Text>
              ) : null}
            </Space>
          )
        }
        return <Tag>未评估</Tag>
      }
    },
    {
      title: '操作',
      width: 220,
      render: (_, record) => (
        <Space>
          <Button type="link" size="small" onClick={() => openReview(record.id)}>
            AI指标
          </Button>
          <Button type="link" size="small" onClick={() => openDetail(record.id)}>
            文字内容
          </Button>
        </Space>
      )
    }
  ]

  const reviewMetricsColumns = useMemo<ColumnsType<InfoReview['scores'][number]>>(
    () => [
      { title: '指标', dataIndex: 'metric_label' },
      { title: 'Key', dataIndex: 'metric_key', width: 140 },
      { title: '分数', dataIndex: 'score', width: 80 }
    ],
    []
  )

  const keyConcepts = useMemo(
    () =>
      (reviewData?.ai_key_concepts ?? []).filter(
        (item): item is string => typeof item === 'string' && item.trim() !== ''
      ),
    [reviewData]
  )

  const aiSummaryLong = useMemo(() => {
    if (!reviewData) return ''
    const longText = (reviewData.ai_summary_long || '').trim()
    if (longText) return longText
    return (reviewData.ai_summary || '').trim()
  }, [reviewData])

  const reviewEvaluatorOptions = useMemo(
    () =>
      (reviewEvaluators || []).map((ev) => ({
        value: ev.key,
        label: ev.label_zh ? `${ev.label_zh} (${ev.key})` : ev.key
      })),
    [reviewEvaluators]
  )

  return (
    <div>
      <Space
        style={{ marginBottom: 16, width: '100%' }}
        size="middle"
        wrap
      >
        <Space.Compact>
          <Popover content={searchScopeContent} trigger="click" placement="bottomLeft">
            <Button
              icon={<FilterOutlined />}
              type={hasCustomSearchScope ? 'primary' : 'default'}
              title="搜索范围"
              style={{ minWidth: 40, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}
            />
          </Popover>
          <Search
            allowClear
            enterButton={
              <Button type="primary" icon={<SearchOutlined />}>
                搜索
              </Button>
            }
            placeholder="搜索关键词（可选范围）"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            onBlur={() => {
              if (searchInput.trim() !== keyword) {
                handleKeywordSearch(searchInput)
              }
            }}
            onSearch={(value) => {
              handleKeywordSearch(value)
            }}
            style={{ width: 340 }}
          />
        </Space.Compact>
        <Select
          allowClear
          options={categoryOptions}
          placeholder="按分类筛选"
          style={{ width: 220 }}
          value={category ?? undefined}
          onChange={(value) => {
            setPage(1)
            setCategory(value ?? null)
          }}
        />
        <Select
          allowClear
          options={sourceOptions}
          placeholder="按来源筛选"
          style={{ width: 220 }}
          value={source ?? undefined}
          onChange={(value) => {
            setPage(1)
            setSource(value ?? null)
          }}
        />
        <Button
          onClick={() => {
            setPage(1)
            setKeyword('')
            setSearchInput('')
            setCategory(null)
            setSource(null)
            setSearchFields([...DEFAULT_SEARCH_FIELDS])
          }}
        >
          重置筛选
        </Button>
      </Space>
      <Table<InfoListItem>
        rowKey="id"
        columns={columns}
        dataSource={list}
        loading={loading}
        pagination={{
          current: page,
          pageSize,
          total,
          showSizeChanger: true,
          onChange: (nextPage, nextSize) => {
            setPage(nextPage)
            setPageSize(nextSize)
          }
        }}
      />

      <Modal
        destroyOnClose
        title={`文章详情 #${currentInfoId ?? ''}`}
        open={detailVisible}
        onCancel={() => {
          setDetailVisible(false)
          setDetailData(null)
        }}
        footer={null}
        width={720}
      >
        {detailLoading ? (
          <Space style={{ width: '100%', justifyContent: 'center' }}>
            <Spin />
          </Space>
        ) : detailData ? (
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            {(() => {
              const detailItems = [
                { key: 'title', label: '标题', children: detailData.title },
                { key: 'source', label: '来源', children: detailData.source_label || detailData.source }
              ]

              if (detailData.creator) {
                detailItems.push({ key: 'creator', label: '创作者', children: detailData.creator })
              }

              detailItems.push(
                {
                  key: 'category',
                  label: '分类',
                  children: detailData.category ? detailData.category_label || detailData.category : '—'
                },
                { key: 'publish', label: '发布时间', children: detailData.publish || '—' },
                {
                  key: 'link',
                  label: '链接',
                  children: (
                    <Typography.Link href={detailData.link} target="_blank" rel="noreferrer">
                      {detailData.link}
                    </Typography.Link>
                  )
                }
              )

              if (detailData.store_link) {
                detailItems.push({
                  key: 'store_link',
                  label: '商店链接',
                  children: (
                    <Typography.Link href={detailData.store_link} target="_blank" rel="noreferrer">
                      {detailData.store_link}
                    </Typography.Link>
                  )
                })
              }

              return (
                <Descriptions size="small" column={1} items={detailItems} />
              )
            })()}
            <Typography.Title level={5}>正文内容</Typography.Title>
            <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>
              {detailData.detail || '无内容'}
            </Typography.Paragraph>
          </Space>
        ) : (
          <Typography.Text>未找到文章内容</Typography.Text>
        )}
      </Modal>

      <Modal
        destroyOnClose
        title={`AI指标详情 #${currentInfoId ?? ''}`}
        open={reviewVisible}
        onCancel={() => {
          setReviewVisible(false)
          setReviewData(null)
        }}
        footer={null}
        width={760}
      >
        {reviewLoading ? (
          <Space style={{ width: '100%', justifyContent: 'center' }}>
            <Spin />
          </Space>
        ) : reviewData ? (
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            <Space size="large" align="center">
              <Typography.Text strong>评估器:</Typography.Text>
              <Select
                style={{ minWidth: 240 }}
                placeholder="选择评估器"
                options={reviewEvaluatorOptions}
                value={reviewEvaluatorKey || reviewEvaluatorOptions[0]?.value}
                onChange={(value) => {
                  void handleEvaluatorChange(value)
                }}
                loading={reviewLoading}
              />
            </Space>
            {reviewData.has_review ? (
              <>
                <Space size="large">
                  <Typography.Text strong>综合得分:</Typography.Text>
                  <Tag color={scoreTagColor(reviewData.final_score ?? null)}>
                    {typeof reviewData.final_score === 'number' ? reviewData.final_score.toFixed(1) : '—'}
                  </Tag>
                </Space>
                <Space size="large">
                  <Typography.Text strong>更新时间:</Typography.Text>
                  <Typography.Text>{reviewData.updated_at || reviewData.created_at || '—'}</Typography.Text>
                </Space>
                <Table
                  size="small"
                  pagination={false}
                  columns={reviewMetricsColumns}
                  dataSource={reviewData.scores.map((item, index) => ({
                    key: `${item.metric_key}-${index}`,
                    ...item
                  }))}
                />
                <div>
                  <Typography.Title level={5}>AI评价</Typography.Title>
                  <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>
                    {reviewData.ai_comment || '暂无评价'}
                  </Typography.Paragraph>
                </div>
                <div>
                  <Typography.Title level={5}>AI概要（一句话）</Typography.Title>
                  <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>
                    {reviewData.ai_summary || '暂无概要'}
                  </Typography.Paragraph>
                </div>
                <div>
                  <Typography.Title level={5}>AI摘要（约50字）</Typography.Title>
                  <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>
                    {aiSummaryLong || '暂无摘要'}
                  </Typography.Paragraph>
                </div>
                <div>
                  <Typography.Title level={5}>关键概念</Typography.Title>
                  {keyConcepts.length > 0 ? (
                    <Space size={[8, 8]} wrap>
                      {keyConcepts.map((concept, index) => (
                        <Tag key={`${concept}-${index}`}>{concept}</Tag>
                      ))}
                    </Space>
                  ) : (
                    <Typography.Text>暂无关键概念</Typography.Text>
                  )}
                </div>
                {reviewData.raw_response && (
                  <div>
                    <Typography.Title level={5}>原始响应</Typography.Title>
                    <Typography.Paragraph
                      style={{
                        whiteSpace: 'pre-wrap',
                        background: token.colorFillTertiary,
                        color: token.colorText,
                        padding: token.paddingSM,
                        borderRadius: token.borderRadius,
                        border: `1px solid ${token.colorSplit}`,
                        fontFamily: token.fontFamilyCode
                      }}
                    >
                      {reviewData.raw_response}
                    </Typography.Paragraph>
                  </div>
                )}
              </>
            ) : (
              <Typography.Text>
                {reviewEvaluatorKey ? `该评估器无结果（${reviewEvaluatorKey}）` : '暂无评估记录'}
              </Typography.Text>
            )}
          </Space>
        ) : (
          <Typography.Text>暂无评估记录</Typography.Text>
        )}
      </Modal>
    </div>
  )
}
