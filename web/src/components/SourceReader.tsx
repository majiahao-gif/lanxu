import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Drawer, Grid, Spin, message } from 'antd'
import {
  CloseOutlined,
  CopyOutlined,
  LeftOutlined,
  RightOutlined,
  ExpandOutlined,
} from '@ant-design/icons'
import client from '@/api/client'
import { copyText } from '@/utils/clipboard'
import { useAuthStore } from '@/stores/authStore'
import './reader.css'

interface Source {
  source_id: string | null
  chunk_id?: string
  doc_name: string | null
  source_type: string | null
  version?: string
  position?: string
  content?: string
}
type Excerpt = { content: string; context?: string; version?: string; position?: string }
export function copy(value: string) {
  void copyText(value).then((ok) =>
    ok ? message.success('已复制') : message.warning('复制失败，请手动选择文字'),
  )
}

interface ReaderProps {
  sources: Source[]
  current: number
  onSelect: (index: number) => void
  onClose: () => void
  inline?: boolean
  onUnavailable?: () => void
}

export default function SourceReader({
  sources,
  current,
  onClose,
  onSelect,
  inline,
  onUnavailable,
}: ReaderProps) {
  const positionRef = useRef<HTMLSpanElement>(null)
  const selectSource = (index: number) => {
    // At either end the active arrow becomes disabled. Keep focus in the drawer
    // so its Escape handler and keyboard navigation still work.
    if (index === 0 || index === sources.length - 1) {
      positionRef.current?.focus({ preventScroll: true })
    }
    onSelect(index)
  }
  const src = sources[current]
  const user = useAuthStore((s) => s.user?.id)
  const [expanded, setExpanded] = useState(false)
  const [retry, setRetry] = useState(0)
  const [entry, setEntry] = useState<{ key: string; value?: Excerpt; error?: string }>()
  const screen = Grid.useBreakpoint()
  const docked = inline && screen.xl && !expanded
  const key = JSON.stringify([user, src?.source_id, src?.chunk_id, src?.version, retry])
  const state = entry?.key === key ? entry : undefined
  const lost = useRef(onUnavailable)
  lost.current = onUnavailable
  useEffect(() => {
    if (!src) return
    const ctrl = new AbortController()
    const { source_id: id, chunk_id: chunk, version, source_type: type } = src
    if (!id || !chunk || type !== 'document') {
      setEntry({
        key,
        value: src.content ? { content: src.content, position: src.position } : undefined,
        error: src.content ? undefined : '此来源暂不支持定位原文。',
      })
      return
    }
    client
      .get<unknown, { data: Excerpt }>(
        '/evidence/source/' + encodeURIComponent(id) + '/' + encodeURIComponent(chunk),
        { signal: ctrl.signal, timeout: 15000 },
      )
      .then(({ data }) => {
        if (ctrl.signal.aborted) return
        if (version && version !== data.version) throw Error('原文版本已变化，请重新检索')
        setEntry({ key, value: data })
      })
      .catch((e) => {
        if (ctrl.signal.aborted) return
        setEntry({ key, error: e.message || '读取失败，请重试' })
        if (/版本|不可访问|不存在|权限|已撤|已删除|范围|403|404/.test(e.message)) lost.current?.()
      })
    const focus = () => setRetry((n) => n + 1)
    window.addEventListener('focus', focus)
    return () => {
      ctrl.abort()
      window.removeEventListener('focus', focus)
    }
  }, [key, src])
  useEffect(() => {
    if (!docked) return
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('.ant-modal-wrap,.ant-drawer-open')) onClose()
    }
    document.addEventListener('keydown', esc)
    return () => document.removeEventListener('keydown', esc)
  }, [docked, onClose])
  if (!src) return null
  const data = state?.value
  const close = () => (expanded ? setExpanded(false) : onClose())
  const pane = (
    <section className="source-reader" aria-label="原文阅读">
      <header>
        <strong>原文阅读</strong>
        {docked && (
          <Button
            type="text"
            aria-label="展开阅读"
            icon={<ExpandOutlined />}
            onClick={() => setExpanded(true)}
          />
        )}
        <Button
          type="text"
          aria-label={expanded ? '退出展开' : '关闭原文'}
          icon={<CloseOutlined />}
          onClick={close}
        />
      </header>
      <div className="source-paper" key={key} aria-live="polite">
        <div className="source-file">
          <h3>{src.doc_name || '未命名文档'}</h3>
          <span>{data?.position || src.position}</span>
          {data && (
            <Button
              type="text"
              aria-label="复制原文"
              icon={<CopyOutlined />}
              onClick={() => copy(data.content)}
            />
          )}
        </div>
        {!state && <Spin />}
        {state?.error && (
          <Alert
            type="warning"
            message={state.error}
            action={<Button onClick={() => setRetry((n) => n + 1)}>重试</Button>}
          />
        )}
        {data && (
          <>
            <blockquote>
              <mark>{data.content}</mark>
            </blockquote>
            {data.context && data.context !== data.content && (
              <details>
                <summary>展开上下文</summary>
                <p>{data.context}</p>
              </details>
            )}
            <details className="source-version">
              <summary>来源信息</summary>
              {data.version && <p>版本 {data.version}</p>}
              {src.chunk_id && (
                <p>
                  片段 {src.chunk_id}{' '}
                  <Button
                    type="text"
                    aria-label="复制片段编号"
                    icon={<CopyOutlined />}
                    onClick={() => copy(src.chunk_id!)}
                  />
                </p>
              )}
            </details>
          </>
        )}
      </div>
      <footer>
        <Button
          type="text"
          aria-label="上一处"
          disabled={current === 0}
          onClick={() => selectSource(current - 1)}
        >
          <LeftOutlined />
          上一处
        </Button>
        <span ref={positionRef} tabIndex={-1} aria-live="polite">
          {current + 1} / {sources.length}
        </span>
        <Button
          type="text"
          aria-label="下一处"
          disabled={current === sources.length - 1}
          onClick={() => selectSource(current + 1)}
        >
          下一处
          <RightOutlined />
        </Button>
      </footer>
    </section>
  )
  if (docked) return <aside className="source-dock">{pane}</aside>
  return (
    <Drawer
      open
      title="原文阅读"
      width={screen.sm ? (expanded ? 780 : 530) : '100%'}
      onClose={close}
      styles={{ body: { padding: 0 }, header: { display: 'none' } }}
      className="source-drawer"
    >
      {pane}
    </Drawer>
  )
}
