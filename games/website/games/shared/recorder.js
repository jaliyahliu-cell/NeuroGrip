/* Whole game F(t) and scoring window use distinct clocks. One attempt, one stable key. */
(function(){
  const prefix=NG.prefix+'pending:'
  let current=null,latest=null,seq=0
  const status=NG.status
  function announceBackups(){
    document.querySelectorAll('[data-save-curve]').forEach(b=>b.hidden=!latest)
  }
  function backup(){if(latest)NG.download('NeuroGrip-'+latest.data.attemptId+'.json',latest)}
  document.querySelectorAll('[data-save-curve]').forEach(b=>b.onclick=backup)
  function pending(){
    try{return Object.keys(localStorage).filter(k=>k.startsWith(prefix))}catch{return []}
  }
  async function commit(item,urgent=false,quiet=false){
    const key=prefix+item.data.attemptId,ticket=++seq
    let cached=false
    if(urgent){
      latest=item;announceBackups()
      try{localStorage.setItem(key,JSON.stringify(item));cached=true}catch{}
      if(!quiet)status('正在保存本局曲线…')
    }
    const saved=await ngCurveDB.record(item.data,item.result,item.session)
    if(saved){
      if(urgent)NG.store.removeItem(key)
      if(urgent&&!quiet&&ticket===seq)status((item.data.finished?'本局已保存':'已保存未完成记录')+' · '+item.data.fullSamples.length+' 个全程采样点')
    }else if(ticket===seq){
      if(item.result)globalThis.ngMonitor?.failed()
      latest=item;announceBackups()
      status(cached?'曲线暂存本机，未写入数据库。请下载备份，下次打开时自动重试。':'存储不可用，请立即下载本局曲线，离开页面后可能丢失。')
    }
  }
  function snapshot(reason,urgent){
    if(!current||!current.fullSamples.length)return
    const data={...current,fullSamples:current.fullSamples.slice(),samples:current.fullSamples.map(p=>p.slice(0,2)),finished:false,reason,quality_ok:false}
    void commit({data,result:null,session:null},urgent)
  }
  function interrupt(reason='interrupted'){NG.emg?.end(current,false);snapshot(reason,true);current=null}
  function begin(game,source,sid,id){
    interrupt('restart')
    current={startPerf:performance.now(),game_id:game,source,session_id:sid||id,attemptId:id,userId:NG.owner,startedAt:new Date().toISOString(),sensorFrames:[],fullSamples:[]}
    NG.emg?.begin(current)
    status('正在记录 · 自动暂存')
  }
  function sample(t,pressure,quality){
    if(!current||!Number.isFinite(pressure)||!Number.isFinite(t))return
    if(!current.fullSamples.length)current.origin=t
    current.fullSamples.push([t-current.origin,pressure,quality])
  }
  function finish(d,r,s){
    const raw=current;current=null
    if(!raw)return status('缺少训练起点，未写入曲线。')
    const data={...raw,...d,finished:d.finished!==false,reason:d.finished===false?'manual':'complete'}
    NG.emg?.end(data,data.finished)
    delete data.origin
    if(!data.fullSamples.length)return status('本局没有采集到有效信号。')
    const session={id:s.id,score:s.score,game:s.game,startedAt:raw.startedAt}
    s.startedAt=raw.startedAt
    globalThis.ngMonitor?.pending(data.attemptId)
    void commit({data,result:r,session},true)
  }
  function sensor(m,pressure){
    if(!current)return
    const {seq,sensor_seq,timestamp_ms,time_ms,grip_event,release_event}=m
    const row={seq,sensor_seq,timestamp_ms,time_ms,grip_event,release_event,normalized_force:pressure,received_ms:performance.now()-current.startPerf}
    NG.emg?.add(current,m,row)
    current.sensorFrames.push(row)
  }
  NG.rec={begin,sensor,sample,finish,interrupt,clearBackup(){latest=null;announceBackups();for(const k of pending())NG.store.removeItem(k);status('已清空当前档案曲线')}}
  setInterval(()=>snapshot('checkpoint',false),1000)
  document.addEventListener('visibilitychange',()=>{if(document.hidden)snapshot('hidden',true)})
  addEventListener('pagehide',()=>snapshot('pagehide',true))
  for(const k of pending()){
    try{
      const item=JSON.parse(localStorage.getItem(k))
      if(item.data.userId===NG.owner&&prefix+item.data.attemptId===k)void commit(item,true,true)
    }catch{status('有一条暂存记录无法恢复，请保留浏览器数据。')}
  }
  if(location.protocol==='file:')status('文件模式下档案可能无法共享。建议用 npm start 访问固定地址。')
})()

