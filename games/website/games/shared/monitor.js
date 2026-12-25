(function(){
const model='SynLong V3 Mixed', h=4.270103261458235
const mu=[2.2703128327873348,4.295583571792588], scale=[.191203007203868,.2180252157078597]
const games=['balloon_flight','rhythm_training'], names=['气球飞行','节奏训练']
function day(t){
 const d=new Date(t)
 return Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/86400000
}
function features([a,b,c,d,e,f,g,k]){
 return [.8*Math.log1p(a)+.2*Math.log1p(b),.4*Math.log(d+10)+.35*Math.log(e+10)+.25*Math.log(f+10)+.003*g+.001*k]
}
function evaluate(rows,owner,source){
 const map=new Map()
 for(const r of rows){
  const i=games.indexOf(r.gameId),t=Date.parse(r.startedAt)
  if(i<0||r.userId!==owner||r.source!==source||!Number.isFinite(t))continue
  const key=day(t)
  if(!map.has(key))map.set(key,[])
  const pair=map.get(key),x=r.result?.metrics?.map(m=>m.value)
  if(!r.finished||r.data?.quality_ok===false||r.result?.version!=='FT-1'||x?.length!==[3,5][i]||!x.every(v=>Number.isFinite(v)&&v>=0))continue
  if(!pair[i]||pair[i].t<t)pair[i]={id:r.id,t,x}
 }
 let n=0,start,prev,last=0,c=[0,0],sum=[0,0]
 const out=[]
 for(const key of [...map.keys()].sort((a,b)=>a-b)){
  const pair=map.get(key),date=new Date(key*86400000).toISOString().slice(0,10)
  if(prev!==key-1){c=[0,0];last=0}
  prev=key
  const missing=names.filter((_,i)=>!pair[i])
  if(missing.length){out.push({date,missing,status:'待补测 '+missing.join('、')});c=[0,0];last=0;continue}
  start??=key
  const values=pair.flatMap(p=>p.x),x=features(values)
  const base=sum.map((v,i)=>(v+mu[i])/(n+1))
  const z=x.map((v,i)=>(v-base[i])/scale[i])
  c=c.map((v,i)=>Math.max(0,v+Math.max(-3,Math.min(3,z[i]))-.65))
  const peak=Math.max(...c),confirmedScore=Math.min(last,peak)
  const status=confirmedScore>h?'连续两日超限，建议复测':peak>h?'单日超限，待次日确认':n?'未触发连续预警':'首次有效配对，建立参考'
  out.push({date,ids:pair.map(p=>p.id),values,x,base,z,c,peak,confirmedScore,status,n,personalWeight:n/(n+1),personalMean:n?sum.map(v=>v/n):null})
  if(key-start<15){n++;sum=sum.map((v,i)=>v+x[i])}
  last=peak
 }
 return {owner,source,model,h,mu,scale,days:out}
}
if(typeof module==='object'){module.exports=evaluate;return}
if(document.getElementById('demo-root')){window.demoEvaluate=evaluate;return}
const el=id=>document.getElementById(id),select=el('monitor-source')
const labels={sim:'模拟',sensor:'设备',platform:'平台'}
let cache=[],focusId
const fmt=v=>v.toFixed(2)
function render(){
 const report=evaluate(cache,NG.owner,select.value),days=report.days,d=days.at(-1)
 el('monitor-state').textContent=d?d.date+' · '+d.status:'暂无训练记录'
 const detail=el('monitor-detail')
 detail.replaceChildren()
 const add=t=>{const p=document.createElement('p');p.textContent=t;detail.append(p)}
 if(d?.x){
  add('个人历史 '+d.n+' 天 · 个人权重 '+Math.round(100*d.personalWeight)+'% · 模拟群体权重 '+Math.round(100/(1+d.n))+'%')
  for(const [i,name] of ['握力控制','节奏时序'].entries()){
   add(name+'　今日 '+fmt(d.x[i])+'　模拟群体 '+fmt(mu[i])+'　个人 '+(d.n?fmt(d.personalMean[i]):'待积累')+'　综合参考 '+fmt(d.base[i])+'　累积值 '+fmt(d.c[i]))
  }
  add('两日确认值 '+fmt(d.confirmedScore)+' / 阈值 '+fmt(h)+' · 以上为模型指数，越高表示偏差越大。')
 }else if(d)add('请在同一自然日用相同信号来源完成两款游戏。提前退出、质量不足或指标缺失的记录不参与计算。')
 el('monitor-history').textContent=days.slice(-14).reverse().map(v=>v.date+'　'+v.status+(v.x?' · '+fmt(v.peak):'')).join('\n')
 el('monitor-download').disabled=!d
 el('monitor-download').onclick=()=>NG.download('SynLong-'+select.value+'.json',report)
}
select.onchange=render
window.ngMonitor={
 update(rows){
  cache=rows
  const r=rows.find(v=>v.id===focusId)
  if(r||!rows.some(v=>v.source===select.value))select.value=(r||rows.find(v=>Object.hasOwnProperty.call(labels,v.source)))?.source||'sim'
  render()
  if(r){
   const d=evaluate(rows,NG.owner,r.source).days.find(v=>v.date===new Date(day(r.startedAt)*86400000).toISOString().slice(0,10))
   el('monitor-result').textContent='长期监测 · '+(r.result?.metrics?.every(m=>Number.isFinite(m.value))&&r.finished?(d?.status||'未纳入'):'本局指标不完整，未纳入')+' · 模拟参考，仅供研究'
   focusId=null
  }
 },
 pending(id){focusId=id;el('monitor-result').textContent='等待曲线写入后分析'},
 failed(){el('monitor-result').textContent='记录未保存，长期分析未更新';el('monitor-state').textContent='数据库不可用，暂无法分析'}
}
})()
