const {chromium}=require('playwright'), assert=require('node:assert/strict'),{spawn}=require('child_process')
const url='http://127.0.0.1:4192/'
;(async()=>{
const server=spawn(process.execPath,['server.mjs'],{env:{...process.env,PORT:'4192'},windowsHide:true})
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

 await p.goto(url+'games/shared/game.html?game=balloon_flight');await wait()
 await p.evaluate(async()=>{
  for(let i=0;i<4;i++)for(const [j,game_id] of ['balloon_flight','rhythm_training'].entries()){
   const v=i?[99,90,80,350,350,350,80,80]:[9,8,20,60,60,60,0,0]
   const id=i+'-'+j
   ngMonitor.pending(id)
   await ngCurveDB.record({userId:NG.owner,game_id,startedAt:new Date(2025,0,i+1,12).toISOString(),source:'sim',attemptId:id,finished:true,samples:Array.from({length:100},(_,t)=>[t*10,.5])},{version:'FT-1',score:45,metrics:(j?v.slice(3):v.slice(0,3)).map(value=>({value}))},{id})
  }
 })
 const check=()=>p.waitForFunction(()=>document.querySelector('#monitor-state').textContent.includes('连续两日'))
 await check()
 console.log(await p.textContent('#monitor-result'))
 await p.reload();await wait();await check()
 await p.evaluate(()=>{const s=document.querySelector('#monitor-source');s.value='sensor';s.dispatchEvent(new Event('change'))})
 assert.match(await p.textContent('#monitor-state'),/暂无/)
 assert.deepEqual(errors,[])
 console.log('PASS report and reload')
}finally{await browser?.close();server.kill()}
})()
