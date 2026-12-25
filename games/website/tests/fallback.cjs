const {chromium}=require('playwright'), assert=require('node:assert/strict'),{spawn}=require('child_process')
const url='http://127.0.0.1:4190/'
;(async()=>{
const server=spawn(process.execPath,['server.mjs'],{env:{...process.env,PORT:'4190'},windowsHide:true})
let browser
try{
 await new Promise((res,rej)=>{server.stdout.once('data',res);server.once('exit',()=>rej(Error('server unavailable')))})
 browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-gpu','--disable-background-timer-throttling','--disable-renderer-backgrounding','--disable-backgrounding-occluded-windows']})
 const ctx=await browser.newContext({viewport:{width:1180,height:900}})
 await ctx.addInitScript(()=>{window.AudioContext=window.webkitAudioContext=undefined})
 const p=await ctx.newPage(),errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 await ctx.addInitScript(()=>{
   if(location.search.includes('faildb'))Object.defineProperty(window,'indexedDB',{value:undefined})
   HTMLDialogElement.prototype.showModal=undefined
   CanvasRenderingContext2D.prototype.roundRect=undefined
 })
 const base=url+'games/shared/game.html?game=balloon_flight'
 async function visit(extra){
   await p.goto(base+extra)
   await p.waitForFunction(()=>window.ngOnboarding,{},{timeout:5000})
 }
 await visit('&faildb=1')
 await p.evaluate(()=>{
   NG.rec.begin('balloon_flight','sim',null,'unique1')
   NG.rec.sensor({seq:99},.4)
   NG.rec.sample(10,.1,1); NG.rec.sample(60,.5,1); NG.rec.interrupt('reset')
 })
 await p.waitForFunction(()=>document.querySelector('#ng-status').textContent.includes('暂存本机'),null,{timeout:3000})
 assert.equal(await p.evaluate(()=>Object.keys(localStorage).some(k=>k.includes('pending:'))),true)
 await visit('')
 await p.waitForFunction(()=>!Object.keys(localStorage).some(k=>k.includes('pending:')),null,{timeout:3000})
 const rows=await p.evaluate(()=>ngCurveDB.list())
 assert.equal(rows.length,1)
 assert.equal(rows[0].data.sensorFrames[0].seq,99)
 assert.equal(rows[0].data.samples.length,2)
 console.log('offline storage recovery OK')
 await p.route('**/api/games/config/*',r=>r.fulfill({json:{session_id:'sid1',state:'ready',user_id:'guest',game_id:'balloon_flight'}}))
 await visit('&session_id=sid1')
 assert.equal(await p.evaluate(()=>NG.owner),'platform:guest')
 assert.equal(await p.evaluate(async()=>(await ngCurveDB.list()).length),0)
 assert.deepEqual(errors,[])
 console.log('platform / local guest isolation OK')
}finally{await browser?.close();server.kill()}
})()
