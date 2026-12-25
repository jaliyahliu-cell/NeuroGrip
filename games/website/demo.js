const $=id=>document.getElementById(id),fmt=v=>v.toFixed(2),put=(id,s)=>$(id).textContent=s
if(new URLSearchParams(location.search).get('platform')==='1'){
 const home=new URL('/',location.href)
 home.port='8534'
 document.querySelector('#demo-root nav a').href=home.href
}
const scenarios=['稳定表现','突然下降','渐进下降','短暂疲劳']
const descriptions=['仅有日常波动','第 31 天起误差突然增大并持续','从第 31 天开始，误差逐日增大','第 31 天出现短暂波动，次日恢复']
let report,timer,scene=0
function generate(s){
 stop();scene=s
 const rows=[]
 for(let i=1;i<=60;i++){
  const drift=[0,+(i>=31),Math.max(0,i-30)/30,+(i===31)][s]
  const v=drift+.065*Math.sin(i*2)+.045*Math.cos(i*.71)
  const x=[8+14*v,7+9*v,12+32*v,48+90*v,39+75*v,55+93*v,Math.round(3*drift)*100/9,Math.round(drift)*100/3]
  ;['balloon_flight','rhythm_training'].forEach((gameId,j)=>rows.push({id:i+'-'+j,startedAt:new Date(2025,0,i,12).toISOString(),gameId,userId:'demo',source:'demo',finished:true,result:{version:'FT-1',metrics:(j?x.slice(3):x.slice(0,3)).map(value=>({value}))}}))
 }
 report=demoEvaluate(rows,'demo','demo')
 Array.from($('scenes').children).forEach((b,i)=>b.setAttribute('aria-pressed',i===s))
 put('note',descriptions[s]+'。四个情景共享相同的初始轨迹。')
 $('slider').value=60;stop();draw()
}
const colors=['#213e51','#455cb0','#078475','#bd501d']
function chart(id,series,index){
 const days=report.days,W=Math.max(306,$('chart'+id).clientWidth),w=W-52,X=i=>38+w*i/59
 const data=series.map(([,f])=>days.map(f)),hi=Math.max(...data.flat())*1.08,lo=id===2?0:Math.min(...data.flat().filter(Number.isFinite))*.94
 const Y=v=>184-158*(v-lo)/(hi-lo)
 $('key'+id).innerHTML=series.map(([name],k)=>'<span style="color:'+colors[k]+'">'+name+'</span>').join('')
 let svg='<svg role="img" aria-label="'+series.map(a=>a[0]).join('、')+'，第1到60天" viewBox="0 0 '+W+' 214">'
 for(let j=0;j<=4;j++){
  const v=lo+(hi-lo)*j/4,y=Y(v)
  svg+='<path stroke="#dce8e7" d="M38 '+y+'h'+w+'"/><text fill="#456" font-size="11" y="'+(y+4)+'">'+fmt(v)+'</text>'
 }
 for(const i of [0,14,30,44,59])svg+='<text font-size="12" fill="#456" text-anchor="middle" x="'+X(i)+'" y="205">'+(i+1)+'</text>'
 data.forEach((a,k)=>{
  const pts=a.map((v,i)=>v==null?'':X(i)+','+Y(v)).join(' ')
  svg+='<polyline fill="none" stroke="'+colors[k]+'" stroke-width="2.3" stroke-dasharray="'+(k===1?'6 4':k===3?'3 3':'none')+'" points="'+pts+'"/>'
 })
 if(id===2)days.forEach((d,i)=>{if(d.confirmedScore>report.h)svg+='<circle cx="'+X(i)+'" cy="'+Y(d.peak)+'" r="3" fill="#b62631"/>'})
 svg+='<rect x="'+X(index)+'" y="16" width="'+Math.max(0,X(59)-X(index))+'" height="170" fill="white" opacity=".78"/><path stroke="#172e3a" d="M'+X(index)+' 15v170"/>'
 $('chart'+id).innerHTML=svg+'</svg>'
 $('chart'+id).onclick=e=>{stop();$('slider').value=1+Math.round((e.clientX-e.currentTarget.getBoundingClientRect().left-38)*59/w);draw()}
}
function draw(){
 const i=+$('slider').value-1,k=$('channel').selectedIndex,d=report.days[i],p=100*d.personalWeight
 put('day','第 '+(i+1)+' / 60 天');put('status',d.status)
 const first=report.days.findIndex(v=>v.confirmedScore>report.h)
 put('first',first<0||first>i?'截至当天尚未确认超限':'首次确认 · 第 '+(first+1)+' 天')
 put('personal','个人 '+p.toFixed(1)+'%');put('group','群体 '+(100-p).toFixed(1)+'%')
 $('share').style.width=p+'%'
 put('history','已纳入 '+d.n+' 天历史 · '+(i>=15?'参考已固定':'正在建立参考'))
 chart(1,[['当日指数',a=>a.x[k]],['群体均值',()=>report.mu[k]],['个人均值',a=>a.personalMean?.[k]??null],['综合参考',a=>a.base[k]]],i)
 put('values','当日 '+fmt(d.x[k])+'　群体 '+fmt(report.mu[k])+'　个人 '+(d.n?fmt(d.personalMean[k]):'待积累')+'　综合 '+fmt(d.base[k]))
 chart(2,[['单日峰值',a=>a.peak],['阈值 '+fmt(report.h),()=>report.h],['两日较小值',a=>a.confirmedScore]],i)
 put('score','握力累积 '+fmt(d.c[0])+'　时序累积 '+fmt(d.c[1])+'　两日确认值 '+fmt(d.confirmedScore))
 put('metrics',['握力变异系数 %','目标误差（百分点）','区外时间 %','握紧误差 ms','时序波动 ms','松手误差 ms','漏握率 %','长按未完成率 %'].map((s,j)=>s+'　'+fmt(d.values[j])).join('  /  ')+'。所选通道标准化偏差 = ('+fmt(d.x[k])+' − '+fmt(d.base[k])+') ÷ '+report.scale[k].toFixed(4)+' ≈ '+fmt(d.z[k])+'。区外时间仅用于游戏评分，在此模型中权重为零。')
}
function stop(){clearInterval(timer);timer=null;put('play',+$('slider').value===60?'从头播放':'继续播放')}
$('play').onclick=()=>{
 if(timer)return stop()
 if(+$('slider').value===60)$('slider').value=1
 draw();put('play','暂停')
 timer=setInterval(()=>{$('slider').stepUp();draw();if(+$('slider').value===60)stop()},350)
}
scenarios.forEach((name,i)=>{const b=document.createElement('button');b.textContent=name;b.onclick=()=>generate(i);$('scenes').append(b)})
$('channel').onchange=draw
$('slider').oninput=()=>{stop();draw()}
$('reset').onclick=()=>{$('channel').selectedIndex=0;generate(0)}
window.addEventListener('resize',draw)
generate(2)

