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
 await p.addInitScript(()=>{for(const k of ['localStorage','sessionStorage','indexedDB'])Object.defineProperty(window,k,{get(){throw Error('storage access '+k)}})})
 await p.goto(url+'demo.html')
 for(let i=0;i<4;i++){
 await p.locator('#scenes button').nth(i).click()
 const a=await p.evaluate(()=>[report.days.length,report.days.findIndex(d=>d.confirmedScore>report.h)+1])
 console.log(i,a);assert.equal(a[0],60);assert.equal(a[1]>0,i===1||i===2)
 }
 await p.click('#play');await p.waitForTimeout(850);await p.click('#play')
 assert(+await p.inputValue('#slider')<10)
 await p.selectOption('#channel',{index:1})
 await p.setViewportSize({width:375,height:780})
 await p.click('#reset')
 assert.equal(await p.locator('svg').count(),2)
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),375)
 assert.deepEqual(errors,[])
}finally{await browser?.close();server.kill()}
})()
