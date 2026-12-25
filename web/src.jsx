import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'
import Discover from './Discover.jsx'

const pages = import.meta.env.MODE==='pages'
const modes = ['Exact', 'HNSW', 'IVF-Flat', 'IVF-PQ']
const count = value => value.toLocaleString('en-US')
const sizeName = n => n === 1000000 ? '1M' : n / 1000 + 'K'
const time = us => us >= 1000 ? (us / 1000).toFixed(2) + ' ms' : us.toFixed(1) + ' µs'

async function get(path, signal) {
  if(pages)return (await import('./pages.js')).get(path, signal)
  const response = await fetch('/api/' + path, {signal})
  const value = await response.json()
  if (!response.ok || value.error) throw Error(value.error || 'Request failed')
  return value
}

function Stats({items}) {
  return <section className="stats">{items.map(([label,value]) =>
    <div key={label}><strong>{value}</strong><span>{label}</span></div>)}</section>
}

function Fingerprint({values}) {
  return <div className="fingerprint" role="img" aria-label="128 descriptor values, ordered by dimension">
    {values.map((v,i)=><i key={i} title={'Dimension '+i+' · '+v} style={{opacity:0.08+0.92*Math.min(v/150,1)}}/>)}
  </div>
}

// Positions are schematic. Every horizontal link joins an expanded node to a real
// graph neighbor. Dotted vertical lines connect the same row across adjacent levels.
function Graph({events,step,hits,labels}) {
  const ref = useRef()
  useEffect(()=>{
    const canvas=ref.current
    function draw(){
      const width=canvas.clientWidth
      const levels=[...new Set(events.map(e=>e[0]))]
      const height=levels.length*66+16
      const ratio=window.devicePixelRatio || 1
      canvas.style.height=height+'px'
      canvas.width=width*ratio
      canvas.height=height*ratio
      const ctx=canvas.getContext('2d')
      ctx.scale(ratio,ratio)
      const current=events[step-1]
      const winners=new Set(hits.map(h=>h.node??h.id))
      const points=new Map()
      const key=(l,id)=>l+'_'+id
      const nodeLimit=Math.max(8,Math.floor(width/18))
      levels.forEach((level,layer)=>{
        const layerEvents=events.filter(e=>e[0]===level)
        const focus=layerEvents.indexOf(current)
        const start=Math.max(0,focus-Math.floor(nodeLimit/2))
        const expanded=layerEvents.slice(start,start+nodeLimit)
        const returned=level===0 && step===events.length ? Array.from(winners) : []
        const focusRows=level===current[0] ? [current[1]] : []
        const candidates=[...new Set([...expanded.map(e=>e[1]),...expanded.flatMap(e=>e[4])])]
        const visible=new Set([...focusRows,...returned,...candidates].slice(0,nodeLimit))
        const nodes=[...new Set([...candidates,...returned])].filter(id=>visible.has(id))
        const y=42+66*layer
        ctx.fillStyle=level===current[0]?'#204bd8':'#75756c'
        ctx.font='bold 12px monospace'
        ctx.fillText('L'+level,10,y+3)
        nodes.forEach((id,i)=>{
          const x=55+(width-82)*(i+0.5)/nodes.length
          points.set(key(level,id),[x,y+Math.sin(id*1.2)*16])
        })
      })
      function edge(a,b,color,dashed=false){
        if (!a || !b) return
        ctx.setLineDash(dashed?[4,4]:[])
        ctx.beginPath()
        ctx.strokeStyle=color
        ctx.moveTo(...a)
        ctx.lineTo(...b)
        ctx.stroke()
      }
      const visited=new Set()
      const activeNeighbors=new Set(current[4].map(id=>key(current[0],id)))
      events.forEach(([l,id,,,neighbors],i)=>{
        const token=key(l,id)
        if (i<step) visited.add(token)
        const a=points.get(token)
        if (!a) return
        edge(a,points.get(key(l-1,id)),'#726e60',true)
        for (const n of neighbors) edge(a,points.get(key(l,n)),i<step?'#214ad344':'#20202012')
      })
      const active=key(current[0],current[1])
      activeNeighbors.forEach(n=>edge(points.get(active),points.get(n),'#1d48dc'))
      ctx.setLineDash([])
      points.forEach(([x,y],token)=>{
        const win=step===events.length && token.startsWith('0_') && winners.has(Number(token.split('_')[1]))
        ctx.fillStyle=win?'#bdf900':token===active?'#ffce24':visited.has(token)?'#234ee7':activeNeighbors.has(token)?'#ffdb68':'#fffdf5'
        ctx.strokeStyle='#181818'
        ctx.lineWidth=token===active?2.5:1.3
        ctx.beginPath()
        if(win){
          ctx.moveTo(x,y-8)
          ctx.lineTo(x+8,y)
          ctx.lineTo(x,y+8)
          ctx.lineTo(x-8,y)
          ctx.closePath()
        } else ctx.arc(x,y,token===active?7:4.6,0,Math.PI*2)
        ctx.fill()
        ctx.stroke()
      })
      if (labels && points.has(active)) {
        const [x,y]=points.get(active)
        const fullLabel=labels[current[1]]||String(current[1])
        const label=fullLabel.length>28?fullLabel.slice(0,27)+'…':fullLabel
        const w=ctx.measureText(label).width+12
        const left=Math.min(Math.max(3,x-w/2),width-w-3)
        const top=y<34?y+10:y-30
        ctx.fillStyle='#181818'
        ctx.fillRect(left,top,w,19)
        ctx.fillStyle='#ffce24'
        ctx.fillText(label,left+6,top+13)
      }
    }
    const observer=new ResizeObserver(draw)
    observer.observe(canvas)
    draw()
    return ()=>observer.disconnect()
  },[events,step,hits,labels])
  return <canvas ref={ref} aria-label="Schematic of expanded nodes and their neighbors by layer"/>
}

function Replay({data,settings,meta,labels}) {
  const events=data.events
  const [step,setStep]=useState(events.length)
  const [playing,setPlaying]=useState(false)
  useEffect(()=>{
    if (!playing) return
    if (step>=events.length){setPlaying(false);return}
    const timer=setTimeout(()=>setStep(n=>n+1),Math.min(450,6500/events.length))
    return ()=>clearTimeout(timer)
  },[playing,step,events])
  if (!events.length) return <div className="panel exact">Exhaustive scan completed across {count(data.examined)} vectors.</div>
  const graph=settings.method===1
  const [level,id,seen,distance]=events[step-1]
  const visited=new Set(events.slice(0,step).map(e=>e[1]))
  return <section className="panel replay">
    <div className="bar"><b>{graph?'Graph traversal':'Inverted lists'}</b><span>{labels?'Layer '+level+' / '+labels[id]:(graph?'Layer '+level+' / Row ':'List ')+id} · {count(seen)} scores</span></div>
    {graph?<Graph events={events} step={step} hits={data.hits} labels={labels}/>:
      <div className="lists">{Array.from({length:meta.cells},(_,i)=>
        <span className={id===i?'current':visited.has(i)?'visited':''} key={i}>{i}</span>)}</div>}
    <div className="legend">
      {graph?<><span>● Expanded</span><span>○ Adjacent</span><span>◆ Final hits</span></>:<span>Probed in order of centroid distance</span>}
      <small>{graph?'Schematic · sampled nodes and edges':'Centroid'} · {labels?'Cosine':'L2'} {distance.toFixed(labels?3:2)}</small>
    </div>
    <div className="playback">
      <button className="blue" onClick={()=>{if(step===events.length)setStep(1);setPlaying(!playing)}}>{playing?'Pause':step===events.length?'Replay':'Play'}</button>
      <input type="range" min="1" max={events.length} value={step} aria-label="Replay step" onChange={e=>{setPlaying(false);setStep(+e.target.value)}}/>
      <span>{step} / {events.length}</span>
      <button onClick={()=>{setPlaying(false);setStep(step%events.length+1)}}>Step →</button>
    </div>
  </section>
}

function Results({result,meta}) {
  const {data,settings}=result
  const missing=data.exact.filter(id=>!data.hits.some(hit=>hit.id===id))
  return <>
    <Stats items={[[modes[settings.method],'Q'+String(settings.query).padStart(4,'0')],['Search latency',time(data.us)],['Distance evaluations',count(data.examined)],['Recall @ '+settings.k,(100*data.matches/settings.k).toFixed(0)+'%']]}/>
    <Replay data={data} settings={settings} meta={meta}/>
    <div className="between"><h2>Nearest vectors<em>.</em></h2><span>{sizeName(settings.size)} rows / {settings.method===3?'Approximate L2':'Euclidean'}</span></div>
    {missing.length>0 && <p className="miss">Missed exact IDs · {missing.join(', ')}</p>}
    <div className="results">{data.hits.map((hit,i)=>{
      const rank=data.exact.indexOf(hit.id)+1
      return <details key={hit.id} className="panel">
        <summary><b className="rank">{String(i+1).padStart(2,'0')}</b>
          <div className="info"><span>{rank?'Exact #'+rank:'Outside exact top '+settings.k}</span>
          <strong>Vector {hit.id}</strong><small>L2 {hit.distance.toFixed(3)}</small></div>
          <Fingerprint values={hit.vector}/></summary>
        <div className="details"><b>Query descriptor</b><Fingerprint values={data.query}/>
          <b>Result descriptor</b><div className="values">{hit.vector.join(' · ')}</div></div>
      </details>
    })}</div>
  </>
}

function Lab({meta,settings,setSettings}) {
  const [result,setResult]=useState(null)
  const [error,setError]=useState('')
  const [pending,setPending]=useState(true)
  const [draft,setDraft]=useState(String(settings.query))
  useEffect(()=>{
    const controller=new AbortController()
    setPending(true)
    setError('')
    get('search?'+new URLSearchParams(settings),controller.signal)
      .then(data=>{if(!controller.signal.aborted)setResult({settings,data})})
      .catch(err=>{if(!controller.signal.aborted)setError(err.message)})
      .finally(()=>{if(!controller.signal.aborted)setPending(false)})
    return ()=>controller.abort()
  },[settings])
  function change(patch){
    const next={...settings,...patch}
    if(next.method===1) next.budget=Math.max(next.k,next.budget)
    setSettings(next)
  }
  const graph=settings.method===1
  return <>
    <form className="panel controls" onSubmit={e=>{e.preventDefault();change({query:Number(draft)})}}>
      <label>Query ID<input type="number" required min="0" max="9999" value={draft} onChange={e=>setDraft(e.target.value)}/></label>
      <label>Index<select aria-label="Index" value={settings.method} onChange={e=>change({method:+e.target.value,budget:+e.target.value===1?64:4})}>
        {modes.map((name,i)=><option key={name} value={i} disabled={i===1&&!meta.m}>{name}</option>)}</select></label>
      <label>Top K<select value={settings.k} onChange={e=>change({k:+e.target.value})}>{[1,5,10,20,50].map(n=><option key={n}>{n}</option>)}</select></label>
      {settings.method!==0 && <label>{graph?'efSearch':'Probes'}<select value={settings.budget} onChange={e=>change({budget:+e.target.value})}>
        {[...new Set(graph?[settings.k,16,32,64,128,256,512]:[1,2,4,8,16,32,64,128,256,512])].filter(n=>graph?n>=settings.k:n<=meta.cells).map(n=><option key={n}>{n}</option>)}
      </select></label>}
      <button className="blue" disabled={pending}>{pending?'Loading…':'Search ↗'}</button>
    </form>
    {pages&&pending&&!result&&<p role="status">Loading the {sizeName(meta.rows)} index and C++ engine in your browser…</p>}
    {error?<p role="alert">{error}</p>:result && <div aria-busy={pending}><Results key={JSON.stringify(result.settings)} result={result} meta={meta}/></div>}
  </>
}

function Benchmarks({meta}) {
  const [rows,setRows]=useState([])
  const [error,setError]=useState('')
  useEffect(()=>{get('benchmarks').then(setRows).catch(e=>setError(e.message))},[])
  const visible=rows.filter(r=>r.size===meta.rows)
  if(!visible.length)return <p>{error || 'No recorded runs for this size. Run the benchmark sweep first.'}</p>
  return <>
    <div className="between"><h2>Benchmark lab<em>.</em></h2><span>200 queries × 3 passes / K = 10</span></div>
    <figure className="panel"><img alt="Recall at 10 versus mean query latency for the selected dataset" src={pages?'./catalog/recall-'+meta.rows+'.svg':'/api/recall?size='+meta.rows}/></figure>
    <div className="panel tablebox"><table>
      <thead><tr>{['Method','ef / probes','Threads','Recall','Mean','p95','Speedup','QPS','Build','MiB¹'].map(label=><th key={label}>{label}</th>)}</tr></thead>
      <tbody>{visible.map(r=><tr key={[r.method,r.budget,r.workers].join('/')}>
        <th>{r.method}</th><td>{r.budget||'—'}</td><td>{r.workers}</td>
        <td style={{background:'linear-gradient(90deg,#c6f658 '+100*r.recall+'%,transparent 0)'}}>{(r.recall*100).toFixed(1)}%</td>
        <td>{time(r.mean_us)}</td><td>{time(r.p95_us)}</td><td>{r.speedup.toFixed(2)}×</td>
        <td>{count(Math.round(r.qps))}</td><td>{r.build_s.toFixed(3)}s</td>
        <td>{((r.index_bytes+r.vector_bytes)/1048576).toFixed(2)}</td>
      </tr>)}</tbody>
    </table></div>
    <p>¹ Vector and ID arrays plus each index. Speedup compares mean query time to exact search. QPS measures batch throughput.</p>
  </>
}

const tabs=['Search','Benchmarks','Discover']
function Downloads(){
  const [progress,setProgress]=useState(null)
  useEffect(()=>{
    const change=e=>setProgress(e.detail)
    window.addEventListener('vf-download',change)
    return ()=>window.removeEventListener('vf-download',change)
  },[])
  if(!progress)return null
  const {name,loaded,total}=progress
  const file=name.includes('onnx')?'Text encoder':name.includes('wasm')?'Model runtime':
    name.includes('json')?'Catalogue':name.includes('f32')?'Query vectors':'Search index'
  return <div className="bar" role="status"><b>Downloading {file}</b>
    <progress aria-label={file} value={loaded} max={total}/>
    <span>{(loaded/1048576).toFixed(1)} / {(total/1048576).toFixed(1)} MB</span>
  </div>
}
const activeTab=()=>tabs.find(t=>'#'+t.toLowerCase()===location.hash)||'Search'
function App(){
  const [indexes,setIndexes]=useState([])
  const [settings,setSettings]=useState({size:100000,query:42,k:10,method:1,budget:64})
  const [tab,setTab]=useState(activeTab)
  useEffect(()=>{
    const change=()=>setTab(activeTab())
    window.addEventListener('hashchange',change)
    return ()=>window.removeEventListener('hashchange',change)
  },[])
  const [error,setError]=useState('')
  useEffect(()=>{get('indexes').then(list=>{
    if (!list.length) throw Error('Build a local SIFT index first.')
    const initial=list.find(m=>m.rows===(pages?10000:100000))||list[0]
    setSettings(s=>({...s,size:initial.rows,method:initial.m?1:0}))
    setIndexes(list)
  }).catch(e=>setError(e.message))},[])
  const meta=indexes.find(m=>m.rows===settings.size)
  const [fullBench,setFullBench]=useState(false)
  const million=pages&&tab==='Benchmarks'&&fullBench
  return <main>
    <header><b className="mark">VF</b><span>{tab==='Discover'?'TV series / Cosine + MMR':'SIFT1M / 128 dimensions'}</span>
      <nav>{tabs.map(t=><button key={t} aria-pressed={t===tab} onClick={()=>{location.hash=t.toLowerCase()}}>{t}</button>)}</nav>
    </header>
    {pages&&<Downloads/>}
    {tab==='Discover'?<Discover get={get} Replay={Replay} Stats={Stats}/>:<>
    <div className="between hero"><h1>VectorForge<em>.</em></h1>
    <label>Dataset<select value={million?1000000:settings.size} onChange={e=>{
      if(pages&&+e.target.value===1000000){setFullBench(true);return}
      setFullBench(false)
      const target=indexes.find(i=>i.rows===+e.target.value)
      const method=settings.method===1&&!target.m?2:settings.method
      setSettings({...settings,size:target.rows,method,budget:method===1?64:4})
    }}>{indexes.filter(i=>!pages||tab==='Benchmarks'||i.rows!==1000000).map(i=><option value={i.rows} key={i.rows}>{sizeName(i.rows)} vectors</option>)}</select></label></div>
    {pages&&<p>{tab==='Search'?'Live browser search · C++ via WebAssembly · 1K to 100K vectors':'Recorded native benchmarks · 1K to 1M vectors'} · <a href="https://github.com/anulengure5/VectorForge">Source on GitHub ↗</a></p>}
    {error?<p role="alert">{error}</p>:meta && (tab==='Search'?<Lab key={meta.rows} {...{meta,settings,setSettings}}/>:<Benchmarks meta={million?{rows:1000000}:meta}/>)}
    </>}
  </main>
}
createRoot(document.getElementById('root')).render(<App/>)
