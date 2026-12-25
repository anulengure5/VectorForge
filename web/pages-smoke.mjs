// Check live WASM queries and browser inference before deploying the static site.
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome',headless:true})
try{
  const page=await browser.newPage({viewport:{width:1280,height:950}})
  page.setDefaultTimeout(process.env.VF_URL?600000:120000)
  page.on('pageerror',e=>console.log('Page error',e.message))
  page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,400))})
  page.on('response',r=>{if(!r.ok()&&r.status()!==304)console.log(r.status(),r.url().split('?')[0])})
  await page.route('https://static.tvmaze.com/**',route=>route.abort())
  const base=process.env.VF_URL||'http://127.0.0.1:8181/'
  const ready=async selector=>{
    await page.locator(selector+',[role="alert"]').first().waitFor()
    const error=page.getByRole('alert')
    if(await error.count())throw Error(await error.first().innerText())
  }
  const click=name=>page.getByRole('button',{name,exact:true}).click()
  await page.goto(base,{waitUntil:'domcontentloaded'})
  await ready('canvas')
  assert.equal(await page.locator('.results details').count(),10)
  await page.getByLabel('Dataset').selectOption('1000')
  await ready('canvas')
  await page.getByLabel('Index',{exact:true}).selectOption('3')
  await ready('.lists')
  await page.getByLabel('Index',{exact:true}).selectOption('0')
  await ready('.exact')
  console.log('PASS browser HNSW, IVF-PQ and exact search')
  await click('Benchmarks')
  await page.getByLabel('Dataset').selectOption('1000000')
  await ready('table')
  await page.waitForFunction(()=>document.querySelector('figure img')?.naturalWidth>0)
  await click('Discover')
  await ready('.show-card')
  assert.equal(await page.locator('.show-card').count(),5)
  await click('Show graph ↓')
  await ready('canvas')
  console.log('PASS 1M benchmarks, series lookup and HNSW trace')
  await click('Describe')
  await click('A comforting workplace comedy')
  await ready('.show-card')
  assert.equal(await page.locator('.show-card').count(),5)
  console.log('PASS browser BGE description search',await page.locator('.show-card h3').allTextContents())
  await page.setViewportSize({width:375,height:812})
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth))
}finally{
  await browser.close()
}
