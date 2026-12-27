import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Button, Input, Popconfirm, Spin, message } from 'antd'
import client from '@/api/client'
import '@/pages/life.css'

type Fact = {
  id: string
  topic: string
  value: string
  event: string
  end?: string
  source?: string
  previous?: string
}
type View = { enabled: boolean; timeline?: Fact[]; results?: { conflict: boolean; topic: string }[] }
const today = () => new Date(Date.now() + 28800000).toISOString().slice(0, 10)

export default function MemoryTimeline({ embedded = false }: { embedded?: boolean }) {
  const [data, setData] = useState<View>()
  const [at, setAt] = useState('')
  const [topic, setTopic] = useState('')
  const [value, setValue] = useState('')
  const [day, setDay] = useState(today)
  const [replace, setReplace] = useState<Fact>()
  const [source, setSource] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const seq = useRef(0)
  const refresh = useCallback(async (date: string) => {
    const n = ++seq.current
    setError('')
    try {
      const r = await client.get<unknown, { data: View }>('/evidence/memory', {
        params: { at: date || undefined },
      })
      if (n === seq.current) setData(r.data)
    } catch (e) {
      if (n === seq.current) {
        setData(undefined)
        setError((e as Error).message)
      }
    }
  }, [])
  useEffect(() => {
    if (embedded) void refresh('')
  }, [embedded, refresh])
  function reset() {
    setTopic('')
    setValue('')
    setSource('')
    setDay(today())
    setReplace(undefined)
  }
  async function act(method: string, path: string, body?: unknown) {
    if (busy) return
    setBusy(true)
    try {
      await client.request({ method, url: '/evidence/memory' + path, data: body })
      reset()
      if (method === 'post') setAt('')
      await refresh(method === 'post' ? '' : at)
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const view = (
    <>
      {error && (
        <Alert
          type="warning"
          message={error}
          action={<Button onClick={() => refresh(at)}>重试</Button>}
        />
      )}
      {!data && !error && <Spin />}
      {data && (
        <>
          <div className="fact-actions">
            <Button loading={busy} onClick={() => act('put', '?enabled=' + !data.enabled)}>
              {data.enabled ? '关闭明示记忆' : '开启明示记忆'}
            </Button>
            {data.enabled && (
              <>
                <Input
                  type="date"
                  aria-label="按日期查看"
                  value={at}
                  onChange={(e) => setAt(e.target.value)}
                />
                <Button onClick={() => refresh(at)}>按日期查看</Button>
              </>
            )}
          </div>
          {data.enabled && (
            <>
              <form
                className="fact-edit"
                onSubmit={(e) => {
                  e.preventDefault()
                  void act('post', '', {
                    topic,
                    value,
                    event: day,
                    replaces: replace?.id,
                    message_id: source || undefined,
                  })
                }}
              >
                {replace && <p>正在纠正「{replace.value}」</p>}
                <Input
                  aria-label="记忆主题"
                  disabled={!!replace}
                  maxLength={80}
                  placeholder="主题"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                />
                <Input
                  aria-label="查看或记录日期"
                  type="date"
                  value={day}
                  onChange={(e) => setDay(e.target.value)}
                />
                <Input
                  aria-label="记忆内容"
                  maxLength={1000}
                  placeholder="原文或本人明示"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                />
                <Input
                  placeholder="私聊消息 ID（可选）"
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                />
                <Button
                  type="primary"
                  htmlType="submit"
                  disabled={busy || !day || !topic.trim() || !value.trim()}
                >
                  {replace ? '保存纠正' : '记录'}
                </Button>
                {replace && <Button onClick={reset}>取消纠正</Button>}
              </form>
              {data.results
                ?.filter((x) => x.conflict)
                .map((x) => (
                  <Alert
                    key={x.topic}
                    type="warning"
                    message={x.topic + '存在不同说法，请核实并纠正。'}
                  />
                ))}
              {data.timeline?.map((f) => (
                <div className="lt-memory-record" key={f.id}>
                  <small>
                    {f.event} 至 {f.end || '现在'} · {f.previous ? '纠正记录 · ' : ''}
                    {f.source ? '私聊消息 ' + f.source : '本人明示'}
                  </small>
                  <strong>{f.topic}</strong> {f.value}
                  <div>
                    {!f.end && (
                      <Button
                        disabled={busy}
                        type="link"
                        onClick={() => {
                          setTopic(f.topic)
                          setValue(f.value)
                          setDay(today())
                          setSource('')
                          setReplace(f)
                        }}
                      >
                        纠正
                      </Button>
                    )}
                    <Popconfirm
                      title="删除这条记忆？"
                      description="删除后无法恢复。"
                      okText="删除"
                      cancelText="取消"
                      onConfirm={() => act('delete', '/' + f.id)}
                    >
                      <Button type="link" disabled={busy} danger>
                        删除
                      </Button>
                    </Popconfirm>
                  </div>
                </div>
              ))}
              {!data.timeline?.length && <p>该时间范围内没有明示记录。</p>}
            </>
          )}
        </>
      )}
    </>
  )
  if (embedded) return <section className="lt-memory embedded">{view}</section>
  return (
    <details
      className="lt-memory"
      onToggle={(e) => {
        if (e.currentTarget.open) void refresh(at)
      }}
    >
      <summary>长期记忆 · 查看、纠正或关闭</summary>
      {view}
    </details>
  )
}
