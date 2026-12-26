import {useState} from 'react'
import {Alert,Button,Input,Space,Tag,message} from 'antd'
import client from '@/api/client'

type Fact={id:string;topic:string;value:string;event:string;end?:string;source?:string}
type View={enabled:boolean;timeline?:Fact[];results?:{conflict:boolean;topic:string}[]}

export default function MemoryTimeline(){
  const [data,setData]=useState<View>()
  const [topic,setTopic]=useState('方向')
  const [value,setValue]=useState('')
  const [day,setDay]=useState('')
  const [replace,setReplace]=useState<string>()
  const [source,setSource]=useState('')
  const refresh=async()=>{
    try{
      const r=await client.get<unknown,{data:View}>('/evidence/memory',{params:{at:day||undefined}})
      setData(r.data)
    }catch(e){ message.error((e as Error).message) }
  }
  async function act(method:string,path:string,body?:unknown){
    try{
      await client.request({method,url:'/evidence/memory'+path,data:body})
      setValue('');setReplace(undefined);await refresh()
    }catch(e){message.error((e as Error).message)}
  }
  return <details style={{margin:'12px 0'}} onToggle={e=>{if(e.currentTarget.open)void refresh()}}>
    <summary style={{cursor:'pointer'}}>长期记忆 · 查看、纠正或关闭</summary>
    {data&&<Space direction="vertical" style={{width:'100%',padding:12}}>
      <Button onClick={()=>void act('put','?enabled='+!data.enabled)}>{data.enabled?'关闭明示记忆':'开启明示记忆'}</Button>
      {data.enabled&&<>
        <Space wrap>
          <Input placeholder="主题" value={topic} onChange={e=>setTopic(e.target.value)}/>
          <Input type="date" value={day} onChange={e=>setDay(e.target.value)}/>
          <Button onClick={refresh}>按日期查看</Button>
          <Input placeholder="原文或本人明示" value={value} onChange={e=>setValue(e.target.value)}/>
          <Input placeholder="私聊消息 ID（可选）" value={source} onChange={e=>setSource(e.target.value)}/>
          <Button type="primary" disabled={!day||!topic||!value} onClick={()=>void act('post','',{topic,value,event:day,replaces:replace,message_id:source||undefined})}>{replace?'保存纠正':'记录'}</Button>
          {replace&&<Button onClick={()=>setReplace(undefined)}>取消纠正</Button>}
        </Space>
        {data.results?.filter(x=>x.conflict).map(x=><Alert key={x.topic} type="warning" message={x.topic+'存在不同说法，请核实并纠正。'}/>)}
        {data.timeline?.map(f=><div key={f.id}><Tag>{f.event} 至 {f.end||'现在'}</Tag>
          {f.topic} · {f.value} <Button type="link" onClick={()=>{setTopic(f.topic);setReplace(f.id)}}>纠正</Button>
          <Button type="link" danger onClick={()=>void act('delete','/'+f.id)}>删除</Button>
        </div>)}
      </>}
    </Space>}
  </details>
}
