const {chromium}=require('playwright'), assert=require('node:assert/strict'),{spawn}=require('child_process')
const url='http://127.0.0.1:4189/'
;(async()=>{
const server=spawn(process.execPath,['server.mjs'],{env:{...process.env,PORT:'4189'},windowsHide:true})
let browser
try{
 await new Promise((res,rej)=>{server.stdout.once('data',res);server.once('exit',()=>rej(Error('server unavailable')))})
 browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-gpu','--disable-background-timer-throttling','--disable-renderer-backgrounding','--disable-backgrounding-occluded-windows']})
 const ctx=await browser.newContext({viewport:{width:1180,height:900}})
 await ctx.addInitScript(()=>{window.AudioContext=window.webkitAudioContext=undefined})
 const p=await ctx.newPage(),errors=[]
 p.setDefaultTimeout(6000)
 p.on('pageerror',e=>{errors.push(e.message);console.log(e.message)})
 const wait=()=>p.waitForFunction(()=>window.ngOnboarding&&window.ngCurveDB)
 const data=()=>p.evaluate(()=>ngCurveDB.list())
 async function create(n){
 await p.goto(url);await p.fill('#ng-name',n);await p.click('#ng-create button');await p.waitForFunction(n=>document.querySelector('#ng-picker').selectedOptions[0]?.text===n,n)
 return p.inputValue('#ng-picker')
 }
 async function start(k){
 await p.click('#'+k+'-start')
 await p.locator('#onboarding-dialog').waitFor({state:'visible'})
 await p.getByText('跳过并开始',{exact:true}).click()
 }
 const id=await create('Alpha')
 await p.click('.balloon-card');await wait()
 console.log(await p.title(),p.url(),await p.innerText('#ng-owner'))
 await start('balloon')
 const force=v=>p.evaluate(v=>{const s=document.querySelector('#pressure-slider');s.value=v;s.dispatchEvent(new Event('input'))},v)
 await force(1);await p.waitForTimeout(3450);await force(.5)
 await p.waitForSelector('#result-dialog[open]',{timeout:10500})
 await p.waitForFunction(()=>document.querySelector('#ng-result-status').textContent.includes('已保存'))
 let rows=await data()
 assert.equal(rows.length,1);assert.equal(rows[0].userId,'local:'+id)
 assert(rows[0].finished&&rows[0].data.samples.length>rows[0].data.scoreSamples.length)
 console.log('full vs score',rows[0].data.samples.length,rows[0].data.scoreSamples.length)
 await p.reload();await wait();assert.equal((await data()).length,1)
 await p.click('#balloon-start');await p.waitForTimeout(1450);await p.reload();await wait()
 await p.waitForFunction(()=>document.querySelector('#curve-db-count')?.textContent==='2')
 rows=await data();assert(rows.some(x=>!x.finished))
 await p.goto(url+'games/rhythm_training/index.html');await wait();await start('rhythm')
 await p.waitForTimeout(4400);await p.click('#rhythm-stop')
 await p.waitForFunction(()=>document.querySelector('#curve-db-count')?.textContent==='3')
 rows=await data();assert.equal(rows[0].finished,false)
 console.log('refresh, partial, same-user shared OK')
 const other=await create('Bravo')
 await p.click('.rhythm-card');await wait()
 assert.equal((await data()).length,0)
 await start('rhythm')
 await p.waitForSelector('#result-dialog[open]',{timeout:32000});await p.waitForFunction(()=>document.querySelector('#ng-result-status').textContent.includes('已保存'))
 rows=await data();assert.equal(rows[0].userId,'local:'+other);assert(rows[0].data.scoreSamples.length>200)
 console.log('rhythm',rows[0].data.samples.length,rows[0].data.scoreSamples.length)
 await p.goto(url);await p.selectOption('#ng-picker',id);await p.click('.balloon-card');await wait()
 assert.equal((await data()).length,3)
 await p.evaluate(()=>document.querySelector('[data-view=logs]').click())
 await p.waitForSelector('#curve-db-records label');console.log('owner restored',await p.innerText('#curve-db-count'))
 await p.setViewportSize({width:390,height:844})
 for (const v of ['logs','rhythm','balloon','home']){
 await p.evaluate(v=>document.querySelector('[data-view='+v+']').click(),v)
 console.log(v,await p.evaluate(()=>document.documentElement.scrollWidth))
 }
 assert.deepEqual(errors,[])
}finally{await browser?.close();server.kill()}
})()
