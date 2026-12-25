import React, {useEffect, useRef, useState} from 'react'
import './discover.css'

const prompts=['Time travel and family secrets','A comforting workplace comedy','Detectives in a small town']
const format=n=>n.toLocaleString('en-US')
const external={target:'_blank',rel:'noopener noreferrer'}
const blank={genre:'',language:'',decade:''}
const titles=choices=>({mode:'title',q:choices.map(s=>s.id).join(',')})

function TitlePicker({get,seeds,select,search,examples}){
  const [text,setText]=useState('')
  const [open,setOpen]=useState(false)
  const [items,setItems]=useState(examples)
  const [active,setActive]=useState(0)
  const [message,setMessage]=useState('')
  const input=useRef()
  useEffect(()=>{
    const controller=new AbortController()
    setItems([])
    setMessage('')
    setActive(0)
    if(!text.trim()){setItems(examples);return}
    const timer=setTimeout(()=>{
      get('discover/suggest?q='+encodeURIComponent(text),controller.signal).then(rows=>{
        if(controller.signal.aborted)return
        setItems(rows)
        if(!rows.length)setMessage('No title in this sample. Try Describe instead.')
      }).catch(e=>{if(!controller.signal.aborted)setMessage(e.message)})
    },150)
    return ()=>{clearTimeout(timer);controller.abort()}
  },[text,examples])
  const choices=items.filter(s=>!seeds.some(t=>t.id===s.id))
  function add(s){
    if(!s)return
    const next=[...seeds,s]
    setText('')
    setOpen(false)
    select(next)
    search(titles(next))
  }
  return <div className="picker" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setOpen(false)}}>
    {seeds.map(s=><button className="seed" type="button" key={s.id} aria-label={'Remove '+s.name} onClick={()=>{
      const next=seeds.filter(t=>t.id!==s.id)
      select(next)
      search(next.length?titles(next):null)
      setTimeout(()=>input.current?.focus(),0)
    }}>{s.name} <span>×</span></button>)}
    {seeds.length<3 && <input ref={input} aria-label="Search series" autoComplete="off" maxLength={160}
      placeholder={seeds.length?'+ Add another show':'Type a series name'} value={text}
      onFocus={()=>setOpen(true)} onClick={()=>setOpen(true)}
      onChange={e=>{setText(e.target.value);setOpen(true)}}
      onKeyDown={e=>{
        if(e.key==='Escape')setOpen(false)
        if(open && ['ArrowDown','ArrowUp'].includes(e.key)){
          e.preventDefault()
          setActive(i=>Math.min(Math.max(0,choices.length-1),Math.max(0,i+(e.key==='ArrowDown'?1:-1))))
        }
        if(e.key==='Enter' && text.trim()){
          e.preventDefault()
          if(choices[active])add(choices[active])
        }
      }}/>}
    {open&&seeds.length<3&&(message||choices.length>0)&&<div className="suggest panel">
      {message&&<p>{message}</p>}
      {choices.map((s,i)=><button type="button" key={s.id} className={active===i?'focus':''}
        onMouseDown={e=>e.preventDefault()} onClick={()=>add(s)}>
        {s.name} <small>{s.year} · {s.language}</small>
      </button>)}
    </div>}
  </div>
}

function Artwork({show}){
  const [state,setState]=useState('loading')
  return <>
    {state!=='loaded'&&<span className="no-art">{show.name}</span>}
    {state!=='failed'&&<img src={show.poster} alt="" referrerPolicy="no-referrer"
      onLoad={()=>setState('loaded')} onError={()=>setState('failed')}/>}
  </>
}

function ShowCard({hit,index,pivot}){
  const {show,score,rank}=hit
  const modal=useRef()
  return <article className="show-card panel">
    <button className="open-show" onClick={()=>modal.current.showModal()} aria-label={'About '+show.name}>
      <div className="artwork"><Artwork show={show}/><b>0{index+1}</b></div>
      <div className="caption">
        <small>{show.premiered.slice(0,4)} · {show.language}</small>
        <h3>{show.name}</h3>
        <p>{show.genres.join(' / ')}</p>
      </div>
    </button>
    <div className="card-foot"><span title="Cosine similarity with the query">{score.toFixed(3)} cos</span>
      <button onClick={()=>pivot(show)}>Similar →</button></div>
    <dialog ref={modal} aria-label={show.name} onClick={e=>{if(e.target===modal.current)modal.current.close()}}>
      <div className="show-detail">
        <div className="bar"><b>Pick 0{index+1} · Cosine rank #{rank}</b>
          <button aria-label="Close" onClick={()=>modal.current.close()}>×</button></div>
        <div className="detail-body">
          <div className="artwork"><Artwork show={show}/></div>
          <div><small>{show.premiered.slice(0,4)} · {show.language} · {show.type}</small>
            <h2>{show.name}</h2>
            <b>{show.genres.join(' · ')}</b>
            <p>{show.summary}</p>
            <a href={show.url} {...external}>View on TVmaze ↗</a>
            <button className="blue" onClick={()=>{modal.current.close();pivot(show)}}>Find similar →</button>
          </div>
        </div>
      </div>
    </dialog>
  </article>
}

export default function Discover({get,Replay}){
  const [info,setInfo]=useState()
  const [seeds,setSeeds]=useState([])
  const [mode,setMode]=useState('title')
  const [topic,setTopic]=useState('')
  const [request,setRequest]=useState(null)
  const [filters,setFilters]=useState(blank)
  const [budget,setBudget]=useState(64)
  const [dial,setDial]=useState(30)
  const [result,setResult]=useState(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [graph,setGraph]=useState(false)
  const filtered=Object.values(filters).some(Boolean)
  useEffect(()=>{
    const controller=new AbortController()
    get('discover',controller.signal).then(data=>{
      const initial=data.examples.slice(0,1)
      setInfo(data)
      setSeeds(initial)
      setRequest(titles(initial))
    }).catch(e=>{if(!controller.signal.aborted)setError(e.message)})
    return ()=>controller.abort()
  },[])
  useEffect(()=>{
    setError('')
    if(!request){setResult(null);setBusy(false);return}
    const controller=new AbortController()
    const params=new URLSearchParams({...request,...filters,budget,diversity:dial})
    setBusy(true)
    const timer=setTimeout(()=>{
      get('discover/search?'+params,controller.signal).then(data=>{
        if(!controller.signal.aborted)setResult(data)
      }).catch(e=>{if(!controller.signal.aborted){setError(e.message);setResult(null)}})
        .finally(()=>{if(!controller.signal.aborted)setBusy(false)})
    },140)
    return ()=>{clearTimeout(timer);controller.abort()}
  },[request,filters,budget,dial])
  function pivot(s){
    setMode('title')
    setSeeds([s])
    setRequest(titles([s]))
    window.scrollTo(0,0)
  }
  function describe(q){
    setTopic(q)
    setRequest({mode:'topic',q})
  }
  if(!info)return <p role={error?'alert':'status'}>{error||'Loading the catalogue…'}</p>
  return <section className="tv">
    <div className="between hero"><h1>TV Discovery<em>.</em></h1>
      <span>{format(info.count)} shows / {info.language.length} languages / {info.genre.length} genres</span></div>
    <div className="panel finder">
      <div className="bar"><b>What do you want to watch?</b>
        <a {...external} href="https://www.tvmaze.com/">Data by TVmaze ↗</a></div>
      <div className="search-line">
        <div className="switch">{['title','topic'].map(type=><button key={type}
          aria-pressed={mode===type} onClick={()=>{
            if(mode===type)return
            setMode(type)
            setRequest(type==='title'?(seeds.length?titles(seeds):null):(topic?{mode:type,q:topic}:null))
          }}>{type==='title'?'By show':'Describe'}</button>)}</div>
        {mode==='title'?<TitlePicker {...{get,seeds,examples:info.examples}} select={setSeeds} search={setRequest}/>:
          <form onSubmit={e=>{e.preventDefault();if(topic.trim())describe(topic.trim())}}>
            <input aria-label="Describe a show" required maxLength={300} value={topic}
              onChange={e=>setTopic(e.target.value)} placeholder="A mystery that unfolds across different timelines…"/>
            <button className="blue">Search →</button>
          </form>}
      </div>
      <div className="examples">{mode==='title'?'Blend up to 3 · Try':'Try'}
        {mode==='title'?info.examples.slice(0,4).map(s=><button key={s.id} onClick={()=>pivot(s)}>{s.name}</button>):
          prompts.map(q=><button key={q} onClick={()=>describe(q)}>{q}</button>)}</div>
      <div className="tuning">
        {Object.keys(filters).map(key=><label key={key}>{key}
          <select aria-label={key[0].toUpperCase()+key.slice(1)} value={filters[key]} onChange={e=>setFilters({...filters,[key]:e.target.value})}>
            <option value="">Any {key}</option>{info[key].map(v=><option key={v}>{v}</option>)}
          </select></label>)}
        <label>efSearch<select disabled={filtered} value={budget} onChange={e=>setBudget(+e.target.value)}>
          {[40,64,128,256].map(v=><option key={v}>{v}</option>)}</select></label>
        <label className="mix"><span>MMR diversity <output>{dial}%</output></span>
          <input aria-label="MMR diversity" type="range" min="0" max="100" step="5" value={dial}
            onChange={e=>setDial(+e.target.value)}/></label>
      </div>
      <div className="note">
        <span>{filtered?'Exact search within filters. ':''}At 0% results follow cosine similarity. Higher settings favor less repetitive picks.</span>
        {filtered&&<button onClick={()=>setFilters(blank)}>Clear filters ×</button>}
      </div>
    </div>
    {error&&<p role="alert">{error}</p>}
    {busy&&!result&&<p role="status">{mode==='topic'?'Encoding locally… The first search loads the model.':'Finding shows…'}</p>}
    {import.meta.env.MODE==='pages'&&mode==='topic'&&<p className="explain">The first description search downloads the browser encoder. Your text stays on this device.</p>}
    {!request&&<p>Choose a show or describe a story to get recommendations.</p>}
    {result&&<section aria-busy={busy}>
      <div className="between picks"><h2>Your picks<em>.</em></h2>
        <span>{busy?'Updating…':result.query}</span>
        {!result.filtered&&<button aria-expanded={graph} onClick={()=>setGraph(!graph)}>{graph?'Hide graph ↑':'Show graph ↓'}</button>}
      </div>
      {result.hits.length===0?<p role="status">No other shows match these filters. Try a broader selection.</p>:<>
        <div className="cards">{result.hits.map((h,i)=><ShowCard key={h.id} hit={h} index={i} pivot={pivot}/>)}</div>
        <div className="readout">
          <span>{result.filtered?'Exact':'HNSW'} <b>{result.us.toFixed(0)} µs</b></span>
          <span>{result.filtered?'Eligible shows':'Exact pool overlap'} <b>{result.filtered?result.examined:result.matches+'/'+result.poolSize}</b></span>
          <span>MMR <b>{result.mmrUs.toFixed(1)} µs</b></span>
          <span title="Mean pairwise cosine distance before and after reranking">Spread <b>{result.originalSpread.toFixed(3)} → {result.spread.toFixed(3)}</b></span>
        </div>
        {graph&&!result.filtered&&<Replay key={JSON.stringify([result.query,result.budget,result.events.length])}
          data={result} settings={{method:1}} labels={result.labels}/>}
        <p className="explain">Spread measures the average cosine distance between picks before and after MMR. Open a show to see its original similarity rank and synopsis.</p>
      </>}
    </section>}
    <details className="source"><summary>Inside the catalogue · {info.date}</summary>
      <p>{format(info.quality)} of {format(info.full)} records passed the text and metadata checks.
        We sampled {format(info.count)} by language, primary genre and decade. {format(info.english)} are English-language productions.
        Title similarity uses 88% text and 12% genre overlap. Describe searches use English synopses. Posters load from TVmaze.</p>
      <p>Adapted from <a href="https://www.tvmaze.com/api" {...external}>TVmaze ↗</a> · <a href="https://creativecommons.org/licenses/by-sa/4.0/" {...external}>CC BY-SA</a> · Cleaned summaries and curated selection.</p>
    </details>
  </section>
}
