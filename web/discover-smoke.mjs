import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome',headless:true})
try{
  const page=await browser.newPage({viewport:{width:1280,height:980}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(30000)
  const click=name=>page.getByRole('button',{name,exact:true}).click()
  const run=async act=>{
    const [r]=await Promise.all([page.waitForResponse(r=>r.url().includes('/api/discover/search?'),{timeout:120000}),act()])
    const data=await r.json()
    assert(r.ok(),data.error)
    await page.locator('[aria-busy=false]').waitFor()
    return data
  }
  await page.goto('http://127.0.0.1:8787/#discover',{waitUntil:'domcontentloaded'})
  const cards=page.locator('.show-card')
  await cards.first().waitFor()
  assert.equal(await cards.count(),5)
  if(process.env.VF_SCREENSHOT){
    await page.waitForFunction(()=>[...document.querySelectorAll('.open-show img')].every(img=>img.complete),null,{timeout:15000}).catch(()=>{})
    await page.screenshot({path:process.env.VF_SCREENSHOT})
    console.log('Posters loaded',await cards.locator('.open-show img').count())
  }
  const slider=page.getByRole('slider',{name:'MMR diversity'})
  const first=await run(()=>slider.press('Home'))
  assert.deepEqual(first.hits.map(h=>h.rank),[1,2,3,4,5])
  const mixed=await run(()=>slider.press('End'))
  assert.equal(mixed.hits[0].id,first.hits[0].id)
  assert(mixed.hits.some((h,i)=>h.id!==first.hits[i].id))
  await cards.first().locator('.open-show').click()
  assert((await page.getByRole('dialog').locator('a').getAttribute('href')).startsWith('https://www.tvmaze.com/shows/'))
  await click('Close')
  await click('Show graph ↓')
  await page.waitForSelector('canvas')
  await click('Replay')
  await click('Pause')
  await click('Step →')
  await page.getByLabel('Search series').fill('Breaking Bad')
  const combo=await run(()=>page.locator('.suggest button').filter({hasText:'Breaking Bad'}).first().click())
  assert(combo.query.includes(' + '))
  const filtered=await run(()=>page.getByLabel('Language',{exact:true}).selectOption('Japanese'))
  assert(filtered.filtered && filtered.hits.every(h=>h.show.language==='Japanese'))
  await run(()=>click('Clear filters ×'))
  await click('Describe')
  const topic=await run(()=>click('Time travel and family secrets'))
  assert.equal(topic.hits.length,5)
  await page.setViewportSize({width:375,height:812})
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth))
  if(process.env.VF_SCREENSHOT)await page.screenshot({path:process.env.VF_SCREENSHOT+'.mobile.png'})
  await run(()=>cards.first().locator('.card-foot button').click())
  await click('Search')
  await page.getByLabel('Query ID').waitFor()
  await click('Discover')
  await cards.first().waitFor()
  assert.deepEqual(errors,[])
  console.log('PASS shows, slider, poster details, blend, filters, topic, pivot, graph, tabs, mobile')
}finally{
  await browser.close()
}
