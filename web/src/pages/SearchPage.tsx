import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Button, Drawer, Dropdown, Grid, Input, Popover, Spin, message } from 'antd'
import {
  CheckCircleOutlined,
  CopyOutlined,
  DownOutlined,
  FileTextOutlined,
  LikeOutlined,
  SearchOutlined,
  RightOutlined,
  HistoryOutlined,
  WarningOutlined,
  CloseOutlined,
  BookOutlined,
  ExperimentOutlined,
  HddOutlined,
  PictureOutlined,
} from '@ant-design/icons'
import EvidenceLab from '@/components/EvidenceLab'
import MemoryTimeline from '@/components/MemoryTimeline'
import SourceReader, { copy } from '@/components/SourceReader'
import { searchApi, type GlobalSearchResult } from '@/api/search'
import { useAuthStore } from '@/stores/authStore'
import './search.css'

const modes = {
  auto: ['自动', '根据问题自动选择检索方式'],
  fast: ['快速', '快速查找相关内容'],
  deep: ['深度', '跨段落补充相关线索'],
  verify: ['证据核验', '核对编号、日期和研究结论的原文依据'],
  verify_versions: ['版本核验', '核实不同记录中的版本与时间变化'],
  keyword: ['关键词', '按关键词匹配原文'],
  dense: ['语义', '查找表达不同、意思相近的段落'],
  hybrid: ['混合', '合并关键词与语义结果'],
  rerank: ['精排', '对候选片段重新评分'],
  lexical_hops: ['纯词法多跳', '沿原文中的词项继续找线索'],
  transfer: ['分型检索', '根据问题和时间选择证据路径'],
  paths: ['证据路径', '查看片段间的关联'],
  time_paths: ['版本关联', '沿版本和时间查找关联原文'],
  paths_rsi: ['路径实验', '试验性的证据排序'],
  time_rsi: ['版本实验', '试验性的版本排序'],
  verify_rsi: ['核验实验', '实验性字段核验'],
  verify_versions_rsi: ['版本核验实验', '实验性版本核验'],
  hops: ['多跳检索', '按证据线索继续检索'],
}
type Mode = keyof typeof modes
const allModes = Object.keys(modes) as Mode[]
const daily: Mode[] = ['auto', 'fast', 'deep', 'verify', 'verify_versions']
const experiments: Mode[] = ['paths_rsi', 'time_rsi', 'verify_rsi', 'verify_versions_rsi']
const channels: Record<string, string> = {
  document: '文档',
  image: '图片',
  memory: '记忆',
  dense: '语义匹配',
  keyword: '关键词',
  local: '本地检索',
  rerank: '精排',
  vector: '向量检索',
  lexical: '关键词',
}
const examples = [
  '对比两版会议纪要中的截止日期',
  '我上传的论文提到了哪些研究局限？',
  '上次组会讨论了什么？',
]
const reasons: Record<string, string> = {
  contradictory_values: '不同原文给出了互相冲突的答案。请核对版本或指定时间。',
  no_attested_clock_or_event: '请提供包含原始日期和事件的记录。',
  missing_bridge_or_terminal: '缺少能把主体与最终记录联系起来的材料。',
  missing_subject_or_edition: '请补充资料名称、所属地区或版本。',
  unrecognized_field: '暂时无法核验这个字段。请明确要核对的日期、名称或编号。',
  no_prior_intent: '未找到该日期之前的意向记录。',
  no_explicit_correction: '还需要明确说明变更的原文。',
  no_evidence: '当前范围内没有可核验的资料。',
}
const kinds = { incomplete: '证据不足', wrong_source: '引用错误', outdated: '记忆过时' }
type Feedback = keyof typeof kinds
const history: { uid?: string; items: { q: string; mode: Mode }[] } = { items: [] }
useAuthStore.subscribe((state, prev) => {
  if (prev.user?.id !== state.user?.id) {
    history.uid = state.user?.id
    history.items = []
  }
})
const isLab = !!document.querySelector('meta[name="lantrace-isolated-lab"]')

export default function SearchPage() {
  const uid = useAuthStore((s) => s.user?.id)
  return <Workspace key={uid} uid={uid} />
}

function Workspace({ uid }: { uid?: string }) {
  const [params, setParams] = useSearchParams()
  const submitted = params.get('q')?.trim() || ''
  const mode =
    allModes.find(
      (m) => m === params.get('mode') && (isLab || !m.startsWith('verify') || !m.endsWith('_rsi')),
    ) || 'auto'
  const [input, setInput] = useState(submitted)
  const [result, setResult] = useState<GlobalSearchResult>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [refresh, bump] = useState(0)
  const [drawer, setDrawer] = useState<'memory' | 'lab' | 'recent'>()
  const [recent, setRecent] = useState(history.uid === uid ? history.items : [])
  const screen = Grid.useBreakpoint()
  const main = screen.lg ? daily : (['auto', 'deep', 'verify'] as Mode[])
  const selected = main.includes(mode)
  const placeholder = '搜索文档、图片、记忆…'
  const search = (q: string, m = mode) => {
    q = q.trim()
    if (q === submitted && m === mode) {
      if (q) bump((n) => n + 1)
      return
    }
    setParams({ ...(q ? { q } : {}), ...(m === 'auto' ? {} : { mode: m }) })
  }
  useEffect(() => {
    setInput(submitted)
    document.querySelector('.app-shell-content')?.scrollTo(0, 0)
    setResult(undefined)
    setError('')
    setLoading(!!submitted)
    if (!submitted) return
    const controller = new AbortController()
    const { signal } = controller
    const start = window.setTimeout(async () => {
      try {
        const { data } = await searchApi.global(submitted, 10, mode, signal)
        if (signal.aborted) return
        setResult(data)
        const prev = history.uid === uid ? history.items : []
        history.uid = uid
        history.items = [
          { q: submitted, mode },
          ...prev.filter((r) => r.q !== submitted || r.mode !== mode),
        ].slice(0, 12)
        setRecent(history.items)
      } catch (e) {
        if (!signal.aborted)
          setError(
            (e as Error).message === 'Network Error'
              ? '网络连接失败，请检查网络。'
              : (e as Error).message,
          )
      } finally {
        if (!signal.aborted) setLoading(false)
      }
    }, 30)
    return () => {
      window.clearTimeout(start)
      controller.abort()
    }
  }, [submitted, mode, uid, refresh])
  const group = (label: string, keys: Mode[]) => ({
    type: 'group' as const,
    label,
    children: keys.map((m) => ({ key: m, label: modes[m][0], title: modes[m][1] })),
  })
  const field = useRef<React.ComponentRef<typeof Input.TextArea>>(null)
  return (
    <main className="lt-search">
      <form
        className="lt-query"
        onSubmit={(e) => {
          e.preventDefault()
          search(input)
        }}
      >
        <div className="lt-input">
          <SearchOutlined />
          <Input.TextArea
            role="searchbox"
            maxLength={1000}
            ref={field}
            variant="borderless"
            value={input}
            placeholder={placeholder}
            aria-label={placeholder}
            autoSize={{ minRows: 1, maxRows: 4 }}
            onChange={(e) => {
              setInput(e.target.value)
              if (!e.target.value && !(e.nativeEvent as InputEvent).isComposing) search('')
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                e.preventDefault()
                if (input.trim()) search(input)
              }
            }}
          />
          {input && (
            <button
              type="button"
              className="lt-clear"
              aria-label="清空搜索"
              onClick={() => {
                setInput('')
                search('')
                field.current?.focus()
              }}
            >
              <CloseOutlined />
            </button>
          )}
        </div>
        <Button type="primary" aria-label="搜索" htmlType="submit" disabled={!input.trim()}>
          {screen.lg ? '搜索' : <SearchOutlined />}
        </Button>
      </form>
      <div className="lt-modebar">
        <div className="lt-modes" aria-label="检索方式">
          {main.map((m) => (
            <button
              key={m}
              title={modes[m][1]}
              aria-pressed={m === mode}
              onClick={() => search(input, m)}
            >
              {modes[m][0]}
            </button>
          ))}
          <Dropdown
            overlayClassName="lt-more-menu"
            trigger={['click']}
            menu={{
              selectedKeys: [mode],
              onClick: ({ key }) => {
                if (key === 'recent' || key === 'memory' || key === 'lab') setDrawer(key)
                else search(input, key as Mode)
              },
              items: [
                ...(!screen.lg
                  ? [
                      { key: 'recent', label: '历史记录' },
                      { key: 'memory', label: '长期记忆' },
                      ...(isLab ? [{ key: 'lab', label: '离线策略实验' }] : []),
                    ]
                  : []),
                ...(!screen.lg
                  ? [
                      group(
                        '常用',
                        daily.filter((m) => !main.includes(m)),
                      ),
                    ]
                  : []),
                group('检索方式', ['keyword', 'dense', 'hybrid', 'rerank']),
                group('线索与版本', ['lexical_hops', 'transfer', 'paths', 'time_paths', 'hops']),
                group('实验模式', isLab ? experiments : ['paths_rsi', 'time_rsi']),
              ],
            }}
          >
            <button aria-pressed={!selected} aria-label="更多方式">
              {selected ? '更多' : modes[mode][0]} <DownOutlined />
            </button>
          </Dropdown>
        </div>
        <div className="lt-options">
          <Button
            type="text"
            aria-label="历史记录"
            title="本次会话的搜索记录"
            icon={<HistoryOutlined />}
            onClick={() => setDrawer('recent')}
          >
            {screen.lg ? '历史记录' : null}
          </Button>
          <Button
            type="text"
            aria-label="长期记忆"
            title="长期记忆"
            icon={<HddOutlined />}
            onClick={() => setDrawer('memory')}
          />
          {isLab && (
            <Button
              type="text"
              aria-label="离线策略实验"
              title="离线策略实验"
              icon={<ExperimentOutlined />}
              onClick={() => setDrawer('lab')}
            />
          )}
        </div>
      </div>
      <Drawer
        open={!!drawer}
        onClose={() => setDrawer(undefined)}
        width={screen.sm ? 480 : '100%'}
        title={drawer === 'recent' ? '本次搜索记录' : drawer === 'memory' ? '长期记忆' : '离线策略实验'}
      >
        {drawer === 'memory' && <MemoryTimeline embedded />}
        {isLab && (
          <div hidden={drawer !== 'lab'}>
            <EvidenceLab />
          </div>
        )}
        {drawer === 'recent' &&
          (recent.length ? (
            <>
              <Button
                type="text"
                onClick={() => {
                  history.items = []
                  setRecent([])
                }}
              >
                清空记录
              </Button>
              {recent.map((r) => (
                <button
                  className="lt-recent"
                  key={r.mode + r.q}
                  onClick={() => {
                    setDrawer(undefined)
                    search(r.q, r.mode)
                  }}
                >
                  <small>{modes[r.mode][0]}</small>
                  {r.q}
                </button>
              ))}
            </>
          ) : (
            <p>本次会话还没有搜索记录。</p>
          ))}
      </Drawer>
      {loading ? (
        <div className="lt-loading" role="status">
          <Spin /> 正在检索资料…
        </div>
      ) : error ? (
        <Alert
          type="warning"
          showIcon
          message={error}
          action={<Button onClick={() => bump((n) => n + 1)}>重新检索</Button>}
        />
      ) : result ? (
        <Results
          result={result}
          key={submitted + mode}
          onLost={() => {
            setResult(undefined)
            setError('原文已变化或访问范围已调整，请重新检索。')
          }}
        />
      ) : (
        <div className="lt-starter">
          <BookOutlined />
          <h2>{modes[mode][1]}</h2>
          <p>输入问题，或从下面的例子开始修改。</p>
          {examples.map((e) => (
            <button
              key={e}
              onClick={() => {
                setInput(e)
                field.current?.focus()
              }}
            >
              <SearchOutlined />
              {e}
              <RightOutlined />
            </button>
          ))}
        </div>
      )}
    </main>
  )
}

function Highlight({ text }: { text: string }) {
  return (
    <>{text.split(/(\b[A-Z]{1,10}\d{2,}\b)/g).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : part))}</>
  )
}

function Results({ result: r, onLost }: { result: GlobalSearchResult; onLost: () => void }) {
  const navigate = useNavigate()
  const [reader, setReader] = useState<number | null>(null)
  const trigger = useRef<HTMLElement | null>(null)
  const open = (n: number, e: React.MouseEvent<HTMLElement>) => {
    trigger.current = e.currentTarget
    setReader(n)
  }
  const close = () => {
    setReader(null)
    const target = trigger.current
    requestAnimationFrame(() => target?.focus({ preventScroll: true }))
  }
  const [filter, setFilter] = useState('全部')
  const [feedback, setFeedback] = useState<Feedback>()
  const [sending, setSending] = useState(false)
  const [pop, setPop] = useState(false)
  const field = r.verified_field
  const allRefs = Array.from(new Set(field?.cited || []))
  const cited = allRefs.flatMap((id) => r.documents.filter((d) => d.chunk_id === id))
  const extra = r.documents.filter((d) => !cited.includes(d))
  const docs = [...cited, ...extra]
  const complete =
    !field?.answered ||
    (allRefs.length > 0 && allRefs.every((id) => cited.some((d) => d.chunk_id === id)))
  const types = [
    ['文档', docs.length],
    ['图片', r.images.length],
    ['记忆', r.memories.length],
  ] as const
  const count = types.reduce((n, [, c]) => n + c, 0)
  const many = types.filter(([, n]) => n > 0).length > 1
  const send = async (kind: Feedback) => {
    if (sending || feedback) return
    setSending(true)
    try {
      await searchApi.feedback(kind, r.evidence_id)
      setFeedback(kind)
      setPop(false)
    } catch {
      message.error('反馈未送达，请重试')
    } finally {
      setSending(false)
    }
  }
  const row = (d: (typeof docs)[number], n: number) => (
    <div key={d.chunk_id} className={'lt-evidence' + (reader === n ? ' selected' : '')}>
      <span className="lt-index">{n + 1}</span>
      <div className="lt-snippet">
        <button
          className="lt-open"
          aria-label={'查看原文 ' + (d.doc_name || '片段') + ' ' + (n + 1)}
          onClick={(e) => open(n, e)}
        >
          <FileTextOutlined />
          <strong title={d.doc_name || undefined}>{d.doc_name || '未命名文档'}</strong>
          {d.position && <small>{d.position}</small>}
          <RightOutlined />
        </button>
        <p>
          <Highlight text={d.content} />
        </p>
        {d.via && <small>关联线索 · {d.via}</small>}
      </div>
    </div>
  )

  return (
    <>
      {!!r.failed?.length && (
        <Alert
          type="warning"
          showIcon
          message={'部分检索未完成 · ' + r.failed.map((k) => channels[k] || '部分来源').join('、')}
        />
      )}
      <div className={'lt-results' + (reader !== null ? ' reading' : '')}>
        <section className="lt-findings">
          {!complete && (
            <Alert
              type="warning"
              showIcon
              message="部分引用无法定位，以下仅展示匹配片段。请重新检索后核对原文。"
            />
          )}
          {complete && field && (
            <div className={'lt-answer' + (!field.answered ? ' missing' : '')} aria-live="polite">
              <h2>
                {field.answered ? <CheckCircleOutlined /> : <WarningOutlined />}
                {field.answered
                  ? '原文核验结果'
                  : field.reason === 'contradictory_values'
                    ? '原文存在冲突'
                    : '需要补充证据'}
              </h2>
              <div className="lt-answer-line">
                <strong className={field.text.length > 16 ? 'long' : ''}>{field.text}</strong>
                <div className="lt-refs">
                  {cited.map((d, i) => (
                    <button
                      key={d.chunk_id}
                      aria-label={'查看引用 ' + (i + 1)}
                      onClick={(e) => open(i, e)}
                    >
                      [{i + 1}]
                    </button>
                  ))}
                </div>
                {field.answered && (
                  <Button
                    type="text"
                    aria-label="复制结论"
                    title="复制结论"
                    icon={<CopyOutlined />}
                    onClick={() => copy(field.text)}
                  />
                )}
              </div>
              <p>
                {field.answered
                  ? '已匹配 ' + cited.length + ' 个原文片段'
                  : reasons[field.reason] || '请核对资料范围或补充原文。'}
              </p>
            </div>
          )}
          {many && (
            <div className="lt-filters">
              {['全部', ...types.filter(([, n]) => n > 0).map(([k]) => k)].map((k) => (
                <Button
                  key={k}
                  type={filter === k ? 'primary' : 'text'}
                  onClick={() => {
                    setFilter(k)
                    setReader(null)
                  }}
                >
                  {k}
                </Button>
              ))}
            </div>
          )}
          {!count && !field && (
            <p className="lt-empty">没有找到匹配内容，试试缩短关键词或切换检索方式。</p>
          )}
          {(filter === '全部' || filter === '文档') && !!docs.length && (
            <>
              <h2 className="lt-heading">
                {cited.length ? '证据路径' : '文档'}
                <small>{cited.length || docs.length} 处来源</small>
              </h2>
              {!!cited.length && <div className="lt-path">{cited.map(row)}</div>}
              {cited.length && extra.length ? (
                <details
                  className="lt-other"
                  onToggle={(e) => {
                    if (!e.currentTarget.open && reader !== null && reader >= cited.length)
                      setReader(null)
                  }}
                >
                  <summary>其他匹配片段 · {extra.length}</summary>
                  {extra.map((d, i) => row(d, cited.length + i))}
                </details>
              ) : (
                !cited.length && extra.map(row)
              )}
            </>
          )}
          {(filter === '全部' || filter === '图片') &&
            r.images.map((img) => (
              <button
                className="lt-recent"
                key={img.chunk_id}
                onClick={() =>
                  navigate(
                    img.source_id ? '/images?image=' + encodeURIComponent(img.source_id) : '/images',
                  )
                }
              >
                <PictureOutlined /> {img.doc_name || '查看图片'}
                <small>{img.content}</small>
              </button>
            ))}
          {(filter === '全部' || filter === '记忆') &&
            r.memories.map((m) => (
              <button className="lt-recent" key={m.id} onClick={() => navigate('/memory')}>
                <HddOutlined /> {m.name} · {m.type}
                {typeof m.confidence === 'number' && ' · 置信度 ' + Math.round(m.confidence * 100) + '%'}
                <small>{m.description}</small>
              </button>
            ))}
          <div className="lt-tools">
            {r.trace && (
              <Popover
                trigger="click"
                open={pop}
                onOpenChange={setPop}
                content={
                  <div className="lt-feedback">
                    {(Object.keys(kinds) as Feedback[]).map((k) => (
                      <Button
                        type="text"
                        disabled={sending || !!feedback}
                        key={k}
                        onClick={() => send(k)}
                      >
                        {kinds[k]}
                      </Button>
                    ))}
                  </div>
                }
              >
                <Button aria-label="反馈" type="text" icon={<LikeOutlined />} disabled={!!feedback}>
                  {feedback ? '已反馈 · ' + kinds[feedback] : '反馈'}
                </Button>
              </Popover>
            )}
            <details>
              <summary>
                检索详情 <DownOutlined />
              </summary>
              <div className="lt-metrics">
                <p>
                  实际检索 {modes[r.mode as Mode]?.[0] || r.mode || '已配置模型'}
                  {r.cache &&
                    ' · ' +
                      (
                        {
                          hit: '命中缓存',
                          miss: '实时计算',
                          coalesced: '共享查询',
                          bypass: '未使用缓存',
                        } as Record<string, string>
                      )[r.cache]}
                </p>
                {r.timing_ms && (
                  <p>
                    检索 {Math.round(r.timing_ms.prepare + r.timing_ms.retrieval)} ms · 排队{' '}
                    {Math.round(r.timing_ms.queue || 0)} ms
                  </p>
                )}
                {r.rank_profile && (
                  <p>
                    {r.rank_profile.device.toUpperCase()} 精排{' '}
                    {r.rank_profile.batch && ' · ' + r.rank_profile.batch + ' 条查询'}
                  </p>
                )}
                {r.trace?.rounds.map((x) => (
                  <p key={x.hop}>
                    第 {x.hop + 1} 轮新增 {x.added.length} 段
                  </p>
                ))}
                {!!r.trace?.missing.length && <p>待核实 {r.trace.missing.join('、')}</p>}
                <p>排序分值仅用于本次查询内比较，不代表置信度。</p>
                {[...r.documents, ...r.images].map((d, i) => (
                  <p key={d.chunk_id}>
                    第 {i + 1} 位 · {d.doc_name} · {d.score?.toFixed(4)} {d.position}{' '}
                    {d.hop != null && '第 ' + (d.hop + 1) + ' 轮'} {d.via} {d.parent_evidence}
                    <br />
                    {d.chunk_id} {d.version}
                  </p>
                ))}
                {r.memories.map((m) => (
                  <p key={m.id}>
                    {m.name} · {m.score}
                  </p>
                ))}
              </div>
            </details>
          </div>
        </section>
        {reader !== null && (
          <SourceReader
            inline
            sources={reader < cited.length ? cited : extra}
            current={reader < cited.length ? reader : reader - cited.length}
            onSelect={(i) => setReader(reader < cited.length ? i : i + cited.length)}
            onClose={close}
            onUnavailable={onLost}
          />
        )}
      </div>
    </>
  )
}
