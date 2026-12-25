// Browser-only transport, dynamically loaded by the Pages build.
const root = new URL('./', document.baseURI).href
let worker
let serial=0
const pending = new Map()
function query(path,signal){
  if(!worker){
    worker=new Worker(new URL('./search-worker.js',import.meta.url),{type:'module'})
    worker.onmessage=({data:{id,result,error,progress}})=>{
      if(progress!==undefined){
        window.dispatchEvent(new CustomEvent('vf-download',{detail:progress}))
        return
      }
      const waiter=pending.get(id)
      if(!waiter)return
      pending.delete(id)
      if(error)waiter.reject(Error(error))
      else waiter.resolve(result)
    }
    worker.onerror=()=>{
      for(const waiter of pending.values())waiter.reject(Error('Search engine failed to load. Reload to retry.'))
      pending.clear()
      worker.terminate()
      worker=null
    }
  }
  return new Promise((resolve,reject)=>{
    const id=++serial
    pending.set(id,{resolve,reject})
    signal?.addEventListener('abort',()=>{
      if(pending.delete(id))reject(new DOMException('Cancelled','AbortError'))
    },{once:true})
    worker.postMessage({id,root,path})
  })
}

export async function get(path,signal){
  if(signal?.aborted)throw new DOMException('Cancelled','AbortError')
  const file={indexes:'indexes.json',benchmarks:'summary.json',discover:'catalogue.json'}[path]
  if(!file)return query(path,signal)
  const response=await fetch(root+'catalog/'+file,{signal})
  if(!response.ok)throw Error('Could not load the demo catalogue. Reload to retry.')
  return response.json()
}
