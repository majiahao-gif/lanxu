import { useState } from 'react'
import { Alert, Button, Space, Tag, message } from 'antd'
import client from '@/api/client'

interface Replay {
  job: string
  pending: number
  count: number
  reference: number
  candidate: number
  eligible: boolean
  history: { id: number; module: string; phase: string; score: number }[]
}
export default function EvidenceLab() {
  const [result, setResult] = useState<Replay>()
  const [busy, setBusy] = useState(false)
  const [active, setActive] = useState(false)
  if (!document.querySelector('meta[name="lantrace-isolated-lab"]')) return null
  async function replay() {
    setBusy(true)
    try {
      const r = await client.post<unknown, { data: Replay }>('/lab/compare')
      setResult(r.data)
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  async function change(on: boolean) {
    setBusy(true)
    try {
      const r = await client.post<unknown, { data: { candidate: boolean } }>(
        '/lab/switch?candidate=' + on,
      )
      setActive(r.data.candidate)
      message.success(r.data.candidate ? '当前账号已试用入围策略' : '已回滚，恢复初始检索配置')
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="lt-lab">
      <Alert type="info" message={active ? '隔离环境 · 本账号正在试用入围策略' : '仅在隔离环境中运行'} />
      <Space direction="vertical" style={{ padding: 12 }}>
        <p>标记反馈后，可用该类别触发六次候选试验。回放仅使用冻结的公开与合成样本。</p>
        <Space wrap>
          <Button loading={busy} disabled={active} onClick={replay}>
            离线回放与对比
          </Button>
          <Button
            type="primary"
            disabled={!result?.eligible || busy || active}
            onClick={() => change(true)}
          >
            试用入围策略
          </Button>
          <Button disabled={busy} onClick={() => change(false)}>
            回滚本地策略
          </Button>
        </Space>
        {result && (
          <>
            <Alert
              type={result.eligible ? 'success' : 'warning'}
              message={
                '验证集 ' +
                result.count +
                ' 题 · 前五完整覆盖率（有标注题） ' +
                (100 * result.reference).toFixed(1) +
                '% → ' +
                (100 * result.candidate).toFixed(1) +
                '%'
              }
            />
            <div>
              {result.history.map((h, i) => (
                <Tag key={i}>
                  第 {i + 1} 次 · 策略 {h.id} · 开发得分 {h.score.toFixed(3)}
                </Tag>
              ))}
            </div>
            <small>
              待复核 {result.pending} 条 · 任务 {result.job}
            </small>
          </>
        )}
      </Space>
    </section>
  )
}
