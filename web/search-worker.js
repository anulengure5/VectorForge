// All computation happens in a worker. Only one snapshot is resident in WebAssembly.
let engine, active, queriesReady, shows, extractor, lastTopic, root
let parts
const network=self.fetch.bind(self)

// Keep the file URLs expected by Transformers.js and ONNX Runtime. Only the
// exact same-origin files listed in the deployment manifest use this transport.
async function fetchParts(input,options){
  const url=new URL(input.url||input,self.location.href).href
  const relative=url.startsWith(root)?url.slice(root.length):''
  const spec=parts[relative]
  if(!spec)return network(input,options)
  const count=Math.ceil(spec.size/spec.chunk)
  const data=new Uint8Array(spec.size)
  const name=relative.split('/').pop()
  let next=0, loaded=0
  async function download(){
    while(next<count){
      const index=next++
      const offset=index*spec.chunk
      for(let attempt=0;attempt<3;attempt++){
        try{
          const res=await network(root+spec.path+'/'+index+'.bin',{signal:AbortSignal.timeout(90000)})
          if(!res.ok)throw Error('HTTP '+res.status)
          const part=new Uint8Array(await res.arrayBuffer())
          if(part.length!==Math.min(spec.chunk,spec.size-offset))throw Error('Incomplete file')
          data.set(part,offset)
          loaded+=part.length
          self.postMessage({progress:{name,loaded,total:spec.size}})
          break
        }catch(e){
          if(attempt===2)throw Error('Could not download '+name+'. Retry the search.')
          await new Promise(resolve=>setTimeout(resolve,500*(attempt+1)))
        }
      }
    }
  }
  await Promise.all(Array.from({length:Math.min(10,count)},download))
  const mime=relative.endsWith('.wasm')?'application/wasm':'application/octet-stream'
  return new Response(data,{headers:{'Content-Type':mime,'Content-Length':String(data.length)}})
}
async function bytes(file){
  const res=await fetch(root+'catalog/'+file+'.gz')
  if(!res.ok)throw Error('Download failed for '+file+'. Check the connection and retry.')
  const buffer=await res.arrayBuffer()
  // Some static hosts decode gzip at the HTTP layer.
  if(new Uint8Array(buffer)[0]!==31)return new Uint8Array(buffer)
  const stream=new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Uint8Array(await new Response(stream).arrayBuffer())
}
async function load(name){
  if(active===name)return
  const [module,snapshot,queries]=await Promise.all([
    engine || import(/* @vite-ignore */ root+'native.mjs').then(m=>m.default()),
    bytes(name+'.vf'),
    !queriesReady && name!=='shows' ? bytes('query.f32') : null
  ])
  engine=module
  if(queries)engine.FS.writeFile('/queries',queries)
  engine.FS.writeFile('/snapshot',snapshot)
  active=null
  try{
    engine.readIndex()
    active=name
    if(queries)queriesReady=true
  }finally{
    engine.FS.unlink('/snapshot')
    if(queries)engine.FS.unlink('/queries')
  }
}
async function embed(text){
  if(lastTopic?.text===text)return lastTopic.values
  if(!extractor){
    const {pipeline,env}=await import(/* @vite-ignore */root+'model/transformers.min.js')
    env.allowLocalModels=true
    env.allowRemoteModels=false
    env.localModelPath=root+'model/'
    env.backends.onnx.wasm.numThreads=1
    env.backends.onnx.wasm.wasmPaths=root+'model/'
    extractor=await pipeline('feature-extraction','Xenova/bge-small-en-v1.5',{dtype:'q8',device:'wasm'})
  }
  const vector=await extractor(text,{pooling:'cls',normalize:true})
  if(vector.data.length!==384||!vector.data.every(Number.isFinite))throw Error('Invalid description vector')
  lastTopic={text,values:Array.from(vector.data)}
  return lastTopic.values
}

function suggest(q){
  const term=q.trim().toLowerCase()
  const names=shows.filter(s=>s.name.toLowerCase().includes(term))
  function rank(s){
    const name=s.name.toLowerCase()
    return name===term?0:name.startsWith(term)?1:2
  }
  return names.sort((a,b)=>rank(a)-rank(b)||b.weight-a.weight||a.name.length-b.name.length)
    .slice(0,10).map(s=>({id:s.id,name:s.name,year:s.premiered.slice(0,4),language:s.language}))
}
async function handle(path){
  const [route,query]=path.split('?')
  const p=Object.fromEntries(new URLSearchParams(query))
  if(route==='search'){
    if(!['1000','10000','100000'].includes(p.size))throw Error('Open the local version for 1M search.')
    await load(p.size)
    return JSON.parse(engine.search([p.query,p.method,p.k,p.budget].map(Number).join(' ')))
  }
  if(!shows){
    const catalogue=bytes('shows.json')
    const [json]=await Promise.all([catalogue,route==='discover/search'?load('shows'):null])
    shows=JSON.parse(new TextDecoder().decode(json))
  }
  if(route==='discover/suggest')return suggest(p.q||'')
  if(route!=='discover/search')throw Error('Unknown search mode')
  const seeds=p.mode==='title'?p.q.split(',').map(x=>shows.findIndex(s=>s.id===Number(x))):[]
  if(seeds.some(i=>i<0))throw Error('Choose a series from the suggestions.')
  const filtered=Boolean(p.genre||p.language||p.decade)
  const allowed=[]
  if(filtered)shows.forEach((s,i)=>{
    if((!p.genre||s.genres.includes(p.genre))&&(!p.language||p.language===s.language)
       &&(!p.decade||s.premiered.slice(0,3)===p.decade.slice(0,3)))allowed.push(i)
  })
  await load('shows')
  const values=seeds.length?seeds:await embed(p.q)
  const line=[+p.budget,+p.diversity,seeds.length,filtered?allowed.length:-1,...values,...allowed].join(' ')
  const result=JSON.parse(engine.search(line))
  result.filtered=filtered
  result.budget=+p.budget
  result.diversity=+p.diversity
  result.query=seeds.length?seeds.map(i=>shows[i].name).join(' + '):p.q
  result.labels=Object.fromEntries(result.events.map(e=>[e[1],shows[e[1]].name]))
  for(const h of result.hits)h.show=shows[h.id]
  return result
}

// Serialize requests because the two tabs share one native snapshot slot.
let queue=Promise.resolve()
self.onmessage=({data})=>{
  queue=queue.then(async()=>{
    root=data.root
    const id=data.id
    try {
      if(!parts){
        parts=await (await network(root+'parts.json')).json()
        self.fetch=fetchParts
      }
      self.postMessage({id,result:await handle(data.path)})
    }
    catch(e){self.postMessage({id,error:e.message||'Cannot open the search data. Reload to retry.'})}
    finally{self.postMessage({progress:null})}
  })
}
