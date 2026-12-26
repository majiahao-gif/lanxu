import EvidenceLab from '@/components/EvidenceLab'
import MemoryTimeline from '@/components/MemoryTimeline'
import { useState } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { useEffect } from 'react'
import {
  Button,
  Card,
  Radio,
  Empty,
  Input,
  Spin,
  Tag,
  Typography,
  message,
} from 'antd'
import {
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  FileTextOutlined,
  HddOutlined,
  PictureOutlined,
} from '@ant-design/icons'
import { searchApi, type GlobalSearchResult } from '@/api/search'

const { Text, Paragraph } = Typography

function memoryTrustTone(confidence?: number | null) {
  const value = typeof confidence === 'number' ? confidence : 0.8
  if (value >= 0.85) return 'high'
  if (value >= 0.75) return 'medium'
  return 'low'
}

function MemoryTrustTag({ confidence }: { confidence?: number | null }) {
  const tone = memoryTrustTone(confidence)
  const label = tone === 'high' ? '高置信' : tone === 'medium' ? '中置信' : '待确认'
  const color = tone === 'high' ? 'success' : tone === 'medium' ? 'processing' : 'warning'
  const value = typeof confidence === 'number' ? confidence : 0.8
  return (
    <Tag
      color={color}
      icon={tone === 'low' ? <ExclamationCircleOutlined /> : <CheckCircleOutlined />}
      style={{ marginLeft: 6 }}
    >
      {label} {Math.round(Math.max(0, Math.min(1, value)) * 100)}%
    </Tag>
  )
}

export default function SearchPage() {
  const [mode, setMode] = useState('auto')
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const [query, setQuery] = useState(params.get('q') ?? '')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<GlobalSearchResult | null>(null)

  const doSearch = async (q: string, selected = mode) => {
    const text = q.trim()
    if (!text) return
    setResult(null)
    setLoading(true)
    setParams({ q: text })
    try {
      const { data } = await searchApi.global(text, 10, selected)

      if (data.failed?.length) message.warning("部分检索未完成：" + data.failed.join("、"))
      setResult(data)
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setLoading(false)
    }
  }

  // 带 ?q= 进来时自动搜一次
  useEffect(() => {
    const q = params.get('q')
    if (q) doSearch(q)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="fluid-page">
      <Radio.Group value={mode} disabled={loading}
        style={{ display:'flex', flexWrap:'wrap', marginBottom:12 }}
        onChange={e=>{ setMode(e.target.value); if(query.trim()) void doSearch(query,e.target.value) }}>
        <Radio.Button value="auto">自动</Radio.Button>
        <Radio.Button value="fast">快速</Radio.Button>
        <Radio.Button value="deep">深度</Radio.Button>
        <Radio.Button value="lexical_hops">纯词法多跳</Radio.Button>
        <Radio.Button value="verify">证据核验</Radio.Button>
        <Radio.Button value="verify_versions">版本核验</Radio.Button>
        <Radio.Button value="transfer">分型检索</Radio.Button>
        <Radio.Button value="paths">证据路径</Radio.Button>
        <Radio.Button value="time_paths">版本关联</Radio.Button>
        <Radio.Button value="paths_rsi">路径实验</Radio.Button>
        <Radio.Button value="time_rsi">版本实验</Radio.Button>
        <Radio.Button value="keyword">关键词</Radio.Button>
        <Radio.Button value="dense">语义</Radio.Button>
        <Radio.Button value="hybrid">混合</Radio.Button>
        <Radio.Button value="rerank">精排</Radio.Button>
      </Radio.Group>
      <div style={{marginBottom:12,color:'#52677c',fontSize:13}}>分型检索会根据问题和时间选择一条证据路径。点击查看原文，核实片段与关联线索。</div>
      <MemoryTimeline />
      <EvidenceLab />
      <Input.Search
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onSearch={value=>void doSearch(value)}
        disabled={loading}
        placeholder="搜索文档、图片、记忆…"
        size="large"
        enterButton="搜索"
        allowClear
        style={{ marginBottom: 20 }}
      />

      {result && !loading && <div style={{marginBottom:16}}>
        <Tag color="cyan">{({verify:'证据核验',verify_rsi:'核验实验',verify_versions:'版本核验',verify_versions_rsi:'版本核验实验',transfer:'分型检索',paths:'证据路径',paths_rsi:'路径实验',time_paths:'版本关联',time_rsi:'版本实验',deep:'深度',hops:'多跳',lexical_hops:'词法多跳',hybrid:'本地混合',keyword:'关键词',rerank:'本地精排',dense:'本地语义'} as Record<string,string>)[result.mode||'']||'已配置模型'}</Tag>
        {result.cache && <Tag>{({hit:'命中缓存',miss:'实时计算',coalesced:'共享查询',bypass:'未使用缓存'} as Record<string,string>)[result.cache]}</Tag>}
        {result.timing_ms && <Tag>检索 {Math.round(result.timing_ms.prepare+result.timing_ms.retrieval)} ms · 入口排队 {Math.round(result.timing_ms.queue || 0)} ms</Tag>}
        {result.rank_profile?.device === 'gpu' && <Tag color="green">GPU 精排 · 本批 {result.rank_profile.batch} 条查询</Tag>}
        {result.rank_profile?.device === 'cpu' && <Tag>CPU 精排</Tag>}
      </div>}
      {result?.mode==='rerank' && <p style={{color:'#5a7181',fontSize:13}}>重排分值仅表示本次查询的相对顺序，可能为负值。排名靠后的文档可能不相关。</p>}
      {result?.verified_field && <div style={{padding:'16px 18px',background:'#f0f6ff',borderRadius:10,marginBottom:12}}>
        <Text type="secondary">{result.verified_field.answered?'原文核验结果':'需要补充证据'}</Text>
        <div style={{fontSize:20,fontWeight:600}}>{result.verified_field.text}</div>
        {result.verified_field.cited.length>0 && <Text type="secondary">已匹配 {result.verified_field.cited.length} 个原文片段，见下方标注</Text>}
      </div>}
      {result?.trace && <p>{result.trace.rounds.map(r=><Tag key={r.hop}>第 {r.hop+1} 轮 · 新增 {r.added.length} 段</Tag>)}
        {result.trace.missing.length>0 && '待核实：'+result.trace.missing.join('、')}</p>}
      {result?.trace && <div style={{display:'flex',alignItems:'center',gap:8,margin:'12px 0 18px'}}><Text type="secondary">提交反馈</Text>
        {(['incomplete','wrong_source','outdated'] as const).map((kind,i)=>
          <Button size="small" key={kind} onClick={async()=>{await searchApi.feedback(kind,result.evidence_id);message.success('已记录，等待复核')}}>{['证据不足','引用错误','记忆过时'][i]}</Button>)}</div>}
      {loading ? (
        <div style={{ textAlign: 'center', padding: 60 }}>
          <Spin />
        </div>
      ) : !result ? (
        <Empty description="输入关键词，一次搜遍知识库、图片与记忆" />
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(18rem, 1fr))',
            gap: 16,
            alignItems: 'start',
          }}
        >
          <ResultColumn
            title="文档"
            icon={<FileTextOutlined />}
            count={result.documents.length}
          >
            {result.documents.map((d, i) => (
              <Card
                key={d.chunk_id}
                size="small"
                hoverable
                styles={{ body: { padding: 12 } }}
                style={{ marginBottom: 10 }}
                onClick={() => navigate('/knowledge')}
              >
                {result.verified_field?.cited.includes(d.chunk_id)&&<Tag color="green">核验依据</Tag>}
                <Text strong>{d.doc_name || '未命名文档'}</Text>
                <Tag color="cyan" style={{marginLeft:8}}>第 {i+1} 位</Tag>
                <Text type="secondary" style={{fontSize:12}}>{result.mode==='rerank'?'重排分值':'排序分值'} {Number(d.score.toFixed(4))}</Text>
                <Paragraph type="secondary" style={{ margin: '4px 0 0', fontSize: 13 }} ellipsis={{ rows: 3 }}>
                  {d.content}
                </Paragraph>
                <details onClick={e=>e.stopPropagation()}>
                  <summary style={{cursor:"pointer",color:"#155cb5"}}>查看原文 · {d.position || d.chunk_id}</summary>
                  {d.hop!==undefined && <p>第 {d.hop+1} 轮 {d.via && ' · 线索 '+d.via+' 来自 '+d.parent_evidence}</p>}
                  <Paragraph copyable>{d.content}</Paragraph>
                  <Text type="secondary">片段 {d.chunk_id} · {d.version}</Text>
                </details>
              </Card>
            ))}
          </ResultColumn>

          {!result.mode && <>
          <ResultColumn
            title="图片"
            icon={<PictureOutlined />}
            count={result.images.length}
          >
            {result.images.map((img) => (
              <Card
                key={img.chunk_id}
                size="small"
                hoverable
                styles={{ body: { padding: 12 } }}
                style={{ marginBottom: 10 }}
                onClick={() => navigate(img.source_id ? `/images?image=${img.source_id}` : '/images')}
              >
                <Text strong>{img.doc_name || '图片'}</Text>
                <Tag style={{ marginLeft: 6 }}>{img.score}</Tag>
                <Paragraph type="secondary" style={{ margin: '4px 0 0', fontSize: 13 }} ellipsis={{ rows: 3 }}>
                  {img.content}
                </Paragraph>
              </Card>
            ))}
          </ResultColumn>

          <ResultColumn
            title="记忆"
            icon={<HddOutlined />}
            count={result.memories.length}
          >
            {result.memories.map((m) => (
              <Card
                key={m.id}
                size="small"
                hoverable
                styles={{ body: { padding: 12 } }}
                style={{ marginBottom: 10 }}
                onClick={() => navigate('/memory')}
              >
                <Text strong>{m.name}</Text> <Tag color="blue">{m.type}</Tag>
                <MemoryTrustTag confidence={m.confidence} />
                <Tag>{m.score}</Tag>
                {m.description && (
                  <Paragraph type="secondary" style={{ margin: '4px 0 0', fontSize: 13 }} ellipsis={{ rows: 3 }}>
                    {m.description}
                  </Paragraph>
                )}
              </Card>
            ))}
          </ResultColumn>
          </>}
        </div>
      )}
    </div>
  )
}

function ResultColumn({
  title,
  icon,
  count,
  children,
}: {
  title: string
  icon: React.ReactNode
  count: number
  children: React.ReactNode
}) {
  return (
    <div>
      <div style={{ marginBottom: 12, fontWeight: 600, fontSize: 15 }}>
        {icon} {title} <Text type="secondary">({count})</Text>
      </div>
      {count === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无结果" />
      ) : (
        children
      )}
    </div>
  )
}
