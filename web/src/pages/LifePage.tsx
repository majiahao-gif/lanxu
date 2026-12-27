import { useNavigate } from 'react-router-dom'
import { SearchOutlined, UploadOutlined, CommentOutlined } from '@ant-design/icons'
import { knowledgeBaseApi } from '@/api/knowledgeBases'
import './life.css'
import { useState, useEffect, useCallback } from 'react'
import { Button, Input, Tabs, Card, Tag, Space, Empty, Alert, message } from 'antd'
import client from '@/api/client'

type EventRow = { title: string; source: string; due: string; line?: number; inferred?: boolean }
type Saved = EventRow & { id: string; state: string; conflict: boolean }
type Library = {
  id: string
  title: string
  group: string
  file: string
  url: string
  note: string
  pages: number
}
type Doc = {
  name: string
  status: string
  indexed: number | null
  hint: string
  updated: string
  progress: number
}
type Trial = {
  window: string
  name: string
  reason: string
  valid: number
  valid_fail: number
  rho: number | null
  fail: number
}
type Board = { today: string; items: Saved[] }
const get = async <T,>(part: string) => (await client.get<unknown, { data: T }>('/life/' + part)).data
const report = (e: unknown) => message.error(e instanceof Error ? e.message : '无法完成操作')
const pad = { marginTop: 14 }
export default function LifePage() {
  const go = useNavigate()
  const [opening, setOpening] = useState(false)
  async function upload() {
    setOpening(true)
    try {
      const { data } = await knowledgeBaseApi.list()
      const kb = data.find((row) => row.is_default) || data[0]
      go(kb ? '/knowledge-bases/' + kb.id : '/knowledge')
    } catch (e) {
      report(e)
    } finally {
      setOpening(false)
    }
  }
  const [board, B] = useState<Board>({ today: '', items: [] })
  const [lib, L] = useState<Library[]>([]),
    [docs, D] = useState<Doc[]>([]),
    [trials, T] = useState<Trial[]>([])
  const [old, O] = useState(''),
    [notice, N] = useState(''),
    [diff, F] = useState<string[]>([]),
    [drafts, A] = useState<EventRow[]>([])
  const [q, Q] = useState(''),
    [tab, S] = useState('items'),
    [filter, G] = useState('')
  const refresh = useCallback(() => get<Board>('items').then(B).catch(report), [])
  useEffect(() => {
    refresh()
    const i = setInterval(refresh, 60000)
    return () => clearInterval(i)
  }, [refresh])
  useEffect(() => {
    if (tab === 'library') get<Library[]>('library').then(L).catch(report)
    if (tab === 'trial') get<Trial[]>('secom').then(T).catch(report)
    if (tab === 'diag') get<Doc[]>('diagnose').then(D).catch(report)
  }, [tab])
  const preview = async () => {
    const r = await client.post<
      unknown,
      { data: { events: EventRow[]; changes: string[]; more: boolean } }
    >('/life/preview', { previous: old, notice })
    A(r.data.events)
    F(r.data.changes)
    if (r.data.more) message.warning('只显示前 50 项，请分段处理')
    if (!r.data.events.length) message.info('未识别到完整日期，请填写如 2026-12-25 或 12月25日')
  }
  const save = async (d: EventRow, i: number) => {
    await client.post('/life/items', { title: d.title, source: d.source, due: d.due })
    A((a) => a.filter((_, index) => index !== i))
    refresh()
    message.success('已确认，同名同日只保留一条')
  }
  const change = async (id: string, state: string) => {
    await client.patch('/life/items/' + id + '?state=' + state)
    refresh()
  }
  const download = async (l: Library) => {
    const blob = await client.get<unknown, Blob>('/life/paper/' + l.id, { responseType: 'blob' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = l.file.split('/').pop() || 'paper.pdf'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  }
  const active = board.items.filter((i) => i.state === 'active')
  const due = active.filter((i) => i.due <= board.today)
  const papers = lib.filter(
    (l) =>
      (!filter || l.group.startsWith(filter)) &&
      [l.title, l.group, l.note, l.id].join(' ').toLowerCase().includes(q.toLowerCase()),
  )
  function edit(i: number, r: Partial<EventRow>) {
    A((a) => a.map((d, j) => (j === i ? { ...d, ...r } : d)))
  }
  return (
    <main className="life-desk">
      <header>
        <div>
          <small>
            {board.today} · {active.length} 项待办
          </small>
          <h1>
            {!board.today
              ? '工作台'
              : due.length
                ? due.length + ' 项今天到期或已逾期'
                : '今天没有到期事项'}
          </h1>
          {active[0] && (
            <p>
              最近截止 {active[0].due} {active[0].title}
            </p>
          )}
        </div>
        <nav>
          <Button type="primary" icon={<SearchOutlined />} onClick={() => go('/search')}>
            搜索资料
          </Button>
          <Button icon={<CommentOutlined />} onClick={() => go('/chat')}>
            继续对话
          </Button>
          <Button loading={opening} icon={<UploadOutlined />} onClick={upload}>
            上传文档
          </Button>
        </nav>
      </header>
      <Tabs
        style={pad}
        activeKey={tab}
        onChange={S}
        items={[
          ['items', '我的日程'],
          ['edit', '通知与纪要'],
          ['library', '科研资料'],
          ['trial', '晶圆复核'],
          ['diag', '入库诊断'],
        ].map(([key, label]) => ({ key, label }))}
      />
      {tab === 'items' && (
        <>
          <div className="life-meta">
            <Button onClick={() => S('edit')}>从通知添加</Button>
            <span>本页每分钟刷新 · 北京时间 · 最多 250 项</span>
          </div>
          {!board.items.length && (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="粘贴通知，识别日期后确认添加" />
          )}
          {board.items.map((i) => (
            <article className="life-row" key={i.id}>
              <Space wrap>
                <Tag color={i.state === 'active' ? (i.due <= board.today ? 'red' : 'blue') : 'default'}>
                  {i.due}{' '}
                  {i.state === 'done'
                    ? '已完成'
                    : i.state === 'cancelled'
                      ? '已撤销'
                      : i.due < board.today
                        ? '已逾期'
                        : i.due === board.today
                          ? '今天'
                          : '待办'}
                </Tag>
                <b>{i.title}</b>
                {i.conflict && i.state === 'active' && <Tag color="orange">同名日期不一致，请核对</Tag>}
              </Space>
              <details>
                <summary>查看原通知</summary>
                <p>{i.source}</p>
              </details>
              {i.state === 'active' ? (
                <Space>
                  <Button onClick={() => change(i.id, 'done').catch(report)}>完成</Button>
                  <Button onClick={() => change(i.id, 'cancelled').catch(report)}>撤销</Button>
                </Space>
              ) : (
                <Button onClick={() => change(i.id, 'active').catch(report)}>恢复</Button>
              )}
            </article>
          ))}
        </>
      )}
      {tab === 'edit' && (
        <>
          <p>粘贴两版纪要可逐行对照。识别明示日期，省略年份按当年处理。仅确认后保存，不调用外部模型。</p>
          <Input.TextArea
            rows={3}
            placeholder="上次纪要（可选）"
            value={old}
            onChange={(e) => {
              O(e.target.value)
              F([])
            }}
          />
          <Input.TextArea
            style={pad}
            rows={5}
            placeholder="例：12月23日 提交组会材料"
            value={notice}
            onChange={(e) => {
              N(e.target.value)
              A([])
              F([])
            }}
          />
          <Button
            style={pad}
            type="primary"
            disabled={!notice.trim()}
            onClick={() => preview().catch(report)}
          >
            识别日期并对比
          </Button>
          {diff.length > 0 && (
            <pre style={{ whiteSpace: 'pre-wrap', background: '#f0f5fa', padding: 16 }}>
              {diff.join('\n')}
            </pre>
          )}
          {drafts.map((d, i) => (
            <Card key={i} style={pad} size="small">
              <p>
                第 {d.line} 行 {d.source} {d.inferred && <Tag color="gold">请核对年份</Tag>}
              </p>
              <Space wrap>
                <Input value={d.title} onChange={(e) => edit(i, { title: e.target.value })} />
                <Input type="date" value={d.due} onChange={(e) => edit(i, { due: e.target.value })} />
                <Button disabled={!d.title.trim() || !d.due} onClick={() => save(d, i).catch(report)}>
                  确认添加
                </Button>
              </Space>
            </Card>
          ))}
        </>
      )}
      {tab === 'library' && (
        <>
          <Input.Search
            placeholder="按标题、专利号、工艺或关键词查找"
            value={q}
            onChange={(e) => Q(e.target.value)}
            allowClear
          />
          <Space wrap style={pad}>
            {['', '01-', '02-', '03-', '04-'].map((v, i) => (
              <Button key={v} type={v === filter ? 'primary' : 'default'} onClick={() => G(v)}>
                {['全部', '长鑫', '根因', '晶圆图', '统计'][i]}
              </Button>
            ))}
            {papers.length} 条 · {papers.filter((x) => x.file).length} 份全文
          </Space>
          {papers.map((l) => (
            <Card size="small" key={l.id} style={pad}>
              <Tag>{l.group.split('/').pop()}</Tag>
              <b>{l.title}</b>
              <p>
                {l.id} {l.note}
              </p>
              <Space>
                {l.file && (
                  <Button onClick={() => download(l).catch(report)}>下载 PDF · {l.pages} 页</Button>
                )}
                {l.url.startsWith('https://') && (
                  <a target="_blank" rel="noreferrer" href={l.url}>
                    原始来源 ↗
                  </a>
                )}
              </Space>
            </Card>
          ))}
        </>
      )}
      {tab === 'trial' && (
        <>
          <Alert
            type="info"
            message="SECOM · 每轮冻结历史前五，在下个时间窗复核。相关性只能筛选线索，不能确认根因。"
          />
          {['W1', 'W2', 'W3', 'W4', 'W5'].map((w) => (
            <Card
              key={w}
              title={w + ' 窗口失败数 ' + (trials.find((t) => t.window === w)?.fail ?? '—')}
              style={pad}
            >
              {trials
                .filter((t) => t.window === w)
                .map((t) => (
                  <p key={t.name}>
                    <b>{t.name}</b> 有效失败 {t.valid_fail} / 有效记录 {t.valid} ρ{' '}
                    {t.rho?.toFixed(3) ?? '—'} <Tag>{t.reason}</Tag>
                  </p>
                ))}
            </Card>
          ))}
        </>
      )}
      {tab === 'diag' && (
        <>
          <Button onClick={() => get<Doc[]>('diagnose').then(D).catch(report)}>
            重新检查最近 50 份文档
          </Button>
          {!docs.length && <Empty description="未发现已上传的文档" />}
          {docs.map((d, i) => (
            <Card key={i} size="small" style={pad}>
              <b>{d.name}</b> {d.status} 索引块 {d.indexed ?? '不可用'}
              <p>{d.hint}</p>
              {d.updated}
            </Card>
          ))}
        </>
      )}
    </main>
  )
}
