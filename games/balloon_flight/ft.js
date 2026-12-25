(function(){
const fail=(ok,msg)=>{if(!ok)throw Error(msg)},num=Number.isFinite
const avg=a=>a.reduce((x,y)=>x+y,0)/a.length
function sd(a){let m=avg(a);return Math.sqrt(avg(a.map(x=>(x-m)**2)))}
const pct=x=>100*Math.max(0,Math.min(1,x))
const labels=['握持变异系数','目标均方根误差','区外时间占比','握紧平均绝对误差','握紧时序标准差','松手平均绝对误差','漏握率','长按未完成率']
const units=['%',' 个百分点','%',' ms',' ms',' ms','%','%']
function calc(d){
 fail(d.quality_ok!==false&&d.finished!==false,'信号质量不足或提前结束，请重新采集')
 const a=d.samples,b=d.game_id==='balloon_flight'
 fail(b||d.game_id==='rhythm_training','请指定游戏')
 fail(Array.isArray(a)&&a.length>=20,'采样不足')
 a.forEach((v,i)=>{
 fail(Array.isArray(v)&&v.length===2&&v.every(num)&&v[1]>=0&&v[1]<=1,'请使用毫秒与 0–1 相对压力')
 if(i)fail(v[0]>a[i-1][0]&&v[0]-a[i-1][0]<=150,'时间戳重复、倒序或断流超过 150 ms')
 })
 let values,points,events=[],extra={}
 if(b){
 const t=d.target??.5,w=d.tolerance??.175
 fail(num(t)&&num(w)&&w>0&&t>w&&t+w<=1,'目标区间无效')
 let total=0,inside=0,s=0,q=0,e=0
 fail(a[0][0]>=0&&a[0][0]<=150,'巡航时间应从 0 开始')
 for(let i=0;i<a.length;i++){
 const [time,p]=a[i],dt=time-(i?a[i-1][0]:0)
 total+=dt;s+=dt*p;q+=dt*p*p;e+=dt*(p-t)**2
 if(Math.abs(p-t)<=w+1e-9)inside+=dt
 }
 fail(inside>=2850&&inside<=3150&&s>0,'需要完整巡航段，含区外时间，累计达标约 3 秒')
 const m=s/total,cv=100*Math.sqrt(Math.max(0,q/total-m*m))/m,rm=Math.sqrt(e/total)
 values=[cv,100*rm,100*(1-inside/total)]
 points=[pct(1-cv/30),pct(1-rm/.30),pct(inside/total)]
 // Time-weighted features from the full cruise trace, before downsampling.
 let high=0,low=0,first=0
 for(let i=0;i<a.length;i++){
   const [time,p]=a[i],prev=i?a[i-1][0]:0,dt=time-prev
   if(p>t+w+1e-9)high+=dt
   if(p<t-w-1e-9)low+=dt
   first+=p*Math.max(0,Math.min(time,total/2)-prev)
 }
 extra={target:t,tolerance:w,inside_ms:inside,above_pct:100*high/total,
        below_pct:100*low/total,half_means:[2*first/total,2*(s-first)/total]}
 }else{
 const on=d.on??.30,off=d.off??.15
 fail(num(on)&&num(off)&&on>off&&off>=0&&on<=1,'握放阈值无效')
 const notes=d.notes
 fail(Array.isArray(notes)&&notes.length===9&&notes.filter(n=>n.duration>0).length===3,'需提供本版 9 个目标，其中 3 个长按')
 notes.forEach(({at,duration},i)=>fail(num(at)&&num(duration)&&duration>=0&&at>=0&&(!i||at>notes[i-1].at+notes[i-1].duration+720),'目标时序错误'))
 fail(a[0][0]<=50&&a.at(-1)[0]>=notes.at(-1).at+notes.at(-1).duration+350,'需从首拍开始，保留末次目标释放后至少 350 ms')
 let held=false,grips=[]
 for(let i=0;i<a.length;i++){
 const [t,p]=a[i],threshold=held?off:on
 if(held?p<=off:p>=on){
 const [t0,p0]=a[i-1]||a[i],time=i?t0+(threshold-p0)*(t-t0)/(p-p0):t
 if(held)grips.at(-1).release=time
 else grips.push({onset:time,release:null})
 held=!held
 }}
 const start=[],end=[]
 for(const n of notes){
 const g=grips.filter(x=>Math.abs(x.onset-n.at)<=360).sort((x,y)=>Math.abs(x.onset-n.at)-Math.abs(y.onset-n.at))[0]
 let release=null
 if(g){
 start.push(g.onset-n.at)
 if(n.duration&&g.release!=null&&Math.abs(g.release-n.at-n.duration)<=360){release=g.release;end.push(Math.abs(release-n.at-n.duration))}
 }
 events.push({...n,onset:g?.onset??null,release})
 }
 const mae=start.length?avg(start.map(Math.abs)):null,jit=start.length>=3?sd(start):null,rel=end.length?avg(end):null
 values=[mae,jit,rel,100*(9-start.length)/9,100*(3-end.length)/3]
 points=[mae,jit,rel].map(x=>x===null?0:pct(1-x/360)).concat([100*start.length/9,100*end.length/3])
 extra={on,off,unmatched_grips:grips.length-start.length}
 }
 return {version:'FT-1',game_id:d.game_id,score:Math.round(avg(points)),metrics:values.map((value,i)=>({name:labels[i+(b?0:3)],value,unit:units[i+(b?0:3)],score:points[i]})),events,...extra}
}
function parse(text,game,chart){
 text=text.trim().replace(/^\uFEFF/,'')
 let d
 if(text.startsWith('{'))d=JSON.parse(text)
 else{
 const lines=text.split(/\r?\n/),header=lines.shift().trim().toLowerCase().split(/[,;\t]/)
 const k=header.indexOf('time_ms'),j=header.indexOf('normalized_force')
 fail(k>=0&&j>=0,'CSV 需含 time_ms,normalized_force')
 d={game_id:game,samples:lines.map(l=>{let v=l.split(/[,;\t]/);return [k,j].map(h=>v[h]?.trim()?Number(v[h]):NaN)})}
 }
 if(d.game_id==='rhythm_training'&&!d.notes)d.notes=chart()
 return d
}
if(typeof module!=='undefined')module.exports={calc,parse}
if(typeof document==='undefined')return
const el=id=>document.getElementById(id),chart=()=>window.ftChart()
const slots={},files={},names={balloon_flight:'气球',rhythm_training:'节奏'}
function paint(r){
 if(r.error)return '<p>'+r.error+'</p>'
 return '<b>'+names[r.game_id]+' · F(t) '+r.score+' / 100</b>'+r.metrics.map(m=>'<div class="ftrow"><span>'+m.name+'</span><span>'+(m.value==null?'未完成':m.value.toFixed(2)+m.unit)+'</span><b>'+Math.round(m.score)+' 分</b></div>').join('')
}
function render(){
 let list=Object.values(slots)
 let ready=list.length===2&&list.every(r=>!r.error)
 let pair=ready&&el('ftconfirm').checked
 el('fttotal').textContent=pair?'双游戏综合表现　'+Math.round(avg(list.map(r=>r.score)))+' / 100':ready?'请确认两局属于同一人、同侧手':'完成或导入两款游戏后计算综合分'
 el('ftcards').innerHTML=list.map(r=>'<section>'+paint(r)+'</section>').join('')
 el('ftconfirm').disabled=!ready
 el('ftsave').disabled=!list.length
}
function remember(d,r){
 slots[d.game_id]=r;files[d.game_id]=d;el('ftconfirm').checked=false;render()
}
function save(obj,name){
 const url=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'})),link=document.createElement('a')
 link.href=url;link.download=name+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
window.ftRecord=(s,d)=>{
 let r
 try{r=calc(d)}catch(e){r={error:e.message,game_id:d.game_id}}
 s.ft=r
 remember(d,r)
}
window.ftShow=s=>{
 const p=el('ftpanel')
 p.innerHTML=s.ft?paint(s.ft):'旧记录缺少完整曲线，请导入原始数据'
 const btn=document.createElement('button');btn.className='button ghost';btn.textContent='查看双游戏分析 · 导入或导出'
 btn.onclick=()=>el('ftdlg').showModal();p.append(btn)
}
el('ftopen').onclick=()=>el('ftdlg').showModal()
el('ftconfirm').onchange=render
el('ftclear').onclick=()=>{for(const k of Object.keys(slots)){delete slots[k];delete files[k]}el('ftconfirm').checked=false;el('fterr').textContent='';render()}
el('ftsave').onclick=()=>save({curves:files,results:slots,total:el('ftconfirm').checked&&Object.keys(slots).length===2?Math.round(avg(Object.values(slots).map(r=>r.score))):null},'NeuroGrip-FT')
el('ftfile').onchange=async e=>{
 const f=e.target.files[0];if(!f)return
 e.target.value=''
 const msg=el('fterr')
 try{
 const raw=await f.text(),obj=raw.trim().startsWith('{')?JSON.parse(raw):null
 const ds=obj?.curves?Object.values(obj.curves):[parse(raw,el('fttype').value,chart)]
 fail(ds.length>0,'没有曲线')
 const results=ds.map(calc)
 ds.forEach((d,i)=>remember(d,results[i]))
 msg.textContent='已读取 '+f.name
 }catch(err){el('ftclear').click();msg.textContent='导入失败，已清空本次配对。'+err.message}
}
render()
})()

