/* Optional normalized envelope paired with force in the same device packet. */
(function(){
 function assess(frames,duration){
   const good=frames.filter(x=>Number.isFinite(x.emg))
   const fallback=reason=>({mode:'force',reason,valid:good.length,total:frames.length})
   if(good.length<20||good.length<frames.length*.8)return fallback('有效肌电不足')
   let last=0,min=1,max=0
   const bins=Array.from({length:10},()=>[])
   for(const x of good){
     if(x.received_ms-last>=1000)return fallback('肌电采样中断')
     last=x.received_ms
     min=Math.min(min,x.emg);max=Math.max(max,x.emg)
     bins[Math.min(9,Math.floor(x.normalized_force*10))].push(x.emg)
   }
   if(duration-last>=1000)return fallback('肌电采样中断')
   if(max-min<.001)return fallback('肌电无明显变化')
   const bands=bins.map((v,i)=>({from:i*10,to:i*10+10,n:v.length,mean:v.reduce((a,b)=>a+b,0)/(v.length||1)})).filter(b=>b.n>=10).sort((a,b)=>b.n-a.n)
   if(!bands.length)return fallback('同力度样本不足')
   return {mode:'force_emg',bands,valid:good.length,total:frames.length}
 }
 if(typeof module==='object'){module.exports=assess;return}
 const box=document.getElementById('use-emg'),hint=document.getElementById('emg-info'),result=document.getElementById('emg-result')
 function refresh(){hint.textContent=box.checked?'等待同步肌电，缺失时仅用力':'仅使用力信号'}
 box.disabled=false;box.checked=false;box.onchange=refresh;refresh()
 NG.emg={
  begin(d){box.disabled=true;result.textContent='';d.emgRequested=box.checked
   if(box.checked)hint.textContent=d.source==='sim'?'模拟模式仅用力，不生成肌电':'等待同步肌电'},
  add(d,m,row){
   if(!d.emgRequested||d.source==='sim')return
   const v=m.emg_normalized??m.emg
   if(Number.isFinite(v)&&v>=0&&v<=1&&row.normalized_force>=0&&row.normalized_force<=1&&m.emg_valid!==false&&m.emg_quality!==0&&m.quality!==0){
    row.emg=v
    if(hint.textContent!=='同步采集中')hint.textContent='同步采集中'
   }
  },
  end(d,complete){
   box.disabled=false;refresh()
   if(!d)return
   const a=d.emgRequested&&complete?assess(d.sensorFrames,performance.now()-d.startPerf):{mode:'force'}
   d.assessment=a
   const b=a.bands?.[0]
   result.textContent=b?'力 + 肌电辅助 · 最常用力度 '+b.from+'–'+b.to+'% 时，平均肌电 '+(100*b.mean).toFixed(1)+'%（'+b.n+' 个同步点）。得分仍按力计算。':'仅用力评估'+(a.reason?' · '+a.reason:'')
  }
 }
})()
