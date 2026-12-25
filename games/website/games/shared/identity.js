/* Shared local identity and accessibility helpers. No remote calls. */
(function(){
  const key='neurogrip.activeProfileId', names='neurogrip.localNames.v2'
  let persistent=true
  const cache=new Map()
  const store={
    getItem(k){if(cache.has(k))return cache.get(k);try{return localStorage.getItem(k)}catch{return cache.get(k)??null}},
    setItem(k,v){try{localStorage.setItem(k,String(v));cache.delete(k)}catch{persistent=false;cache.set(k,String(v))}},
    removeItem(k){cache.delete(k);try{localStorage.removeItem(k)}catch{cache.delete(k)}}
  }
  try{localStorage.getItem(key)}catch{persistent=false}
  const active=()=>store.getItem(key)||'guest'
  const $=id=>document.getElementById(id)
  function status(msg){for(const k of ['ng-status','ng-result-status'])if($(k))$(k).textContent=msg}
  function download(file,data){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}))
    a.download=file;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
  }
  async function profiles(){
    const all=new Map([['guest','访客（共用）']])
    try{for(const [k,v] of Object.entries(JSON.parse(store.getItem(names)||'{}')))all.set(k,v)}catch{}
    try{
      const db=await new Promise((resolve,reject)=>{
        const r=indexedDB.open('NeuroGripProfiles',1)
        r.onupgradeneeded=()=>r.result.createObjectStore('profiles',{keyPath:'id'})
        r.onsuccess=()=>resolve(r.result);r.onerror=r.onblocked=reject
      })
      await new Promise((resolve,reject)=>{
        const r=db.transaction('profiles').objectStore('profiles').getAll()
        r.onsuccess=()=>{for(const p of r.result)all.set(p.id,p.name+' · 测量档案 '+p.id.slice(-4));resolve()}
        r.onerror=reject
      });db.close()
    }catch{}
    for(const id of all.keys())if(String(id).startsWith("platform:"))all.delete(id)
    return all
  }
  window.NG={active,status,profiles,store,download,key}
  if(!Array.prototype.at)Object.defineProperty(Array.prototype,'at',{value:function(i){return this[i<0?this.length+i:i]},configurable:true})
  if(window.CanvasRenderingContext2D&&!CanvasRenderingContext2D.prototype.roundRect)
    CanvasRenderingContext2D.prototype.roundRect=CanvasRenderingContext2D.prototype.rect
  if(!document.createElement('dialog').showModal){
    const proto=window.HTMLDialogElement?.prototype||HTMLElement.prototype
    proto.showModal=function(){
      this._return=document.activeElement;this.setAttribute('open','');this.setAttribute('role','dialog');this.setAttribute('aria-modal','true')
      this.querySelector('button,input')?.focus()
    }
    proto.close=function(){this.removeAttribute('open');this._return?.focus();this.dispatchEvent(new Event('close'))}
    if(!('open' in document.createElement('dialog')))Object.defineProperty(proto,'open',{get(){return this.hasAttribute('open')}})
    document.addEventListener('keydown',e=>{
      const d=Array.from(document.querySelectorAll('dialog[open]')).pop()
      if(!d)return
      if(e.key==='Escape'){e.preventDefault();if(d.dispatchEvent(new Event('cancel',{cancelable:true})))d.close()}
      if(e.key==='Tab'){const els=d.querySelectorAll('button:not(:disabled),input,select,a[href],video');if(els.length&&document.activeElement===els[e.shiftKey?0:els.length-1]){e.preventDefault();els[e.shiftKey?els.length-1:0].focus()}}
    })
  }
  if(!$('ng-picker'))return
  async function refresh(){
    const all=await profiles(),id=active()
    if(!all.has(id))all.set(id,'本地档案 '+id.slice(-6))
    $('ng-picker').replaceChildren(...Array.from(all,([k,v])=>new Option(v,k,false,k===id)))
    if(!persistent)status('浏览器限制了本地存储，无法切换档案，请允许存储后重试。')
    else if(location.protocol==='file:')status('直接打开文件时，浏览器可能隔离各页面的数据。建议用 npm start 从固定地址进入。')
  }
  $('ng-picker').onchange=e=>{store.setItem(key,e.target.value);status('已切换档案。新打开的训练将使用此档案。');refresh()}
  $('ng-create').onsubmit=e=>{
    e.preventDefault()
    const name=$('ng-name').value.trim()
    if(!name)return status('请填写档案名称。')
    const all=JSON.parse(store.getItem(names)||'{}')
    if(Array.from($('ng-picker').options).some(o=>o.text===name))return status('已有同名档案，请直接选择或换一个名字。')
    const id='quick-'+Date.now()+'-'+Math.random().toString(36).slice(2)
    all[id]=name;store.setItem(names,JSON.stringify(all));store.setItem(key,id)
    $('ng-name').value='';status('已创建并选中 '+name);refresh()
  }
  $('ng-legacy').onclick=async()=>{
    try{
      const old=JSON.parse(store.getItem('neurogrip.sessions.v1')||'[]')
      const rows=await new Promise((resolve,reject)=>{
        const r=indexedDB.open('NeuroGripCurveDB')
        r.onerror=r.onblocked=reject
        r.onupgradeneeded=()=>{r.transaction.abort();resolve([])}
        r.onsuccess=()=>{const db=r.result;const q=db.transaction('curves').objectStore('curves').getAll();q.onsuccess=()=>resolve(q.result);q.onerror=reject;db.close()}
      })
      if(!rows.length&&!old.length)return status('未发现旧版未归属记录。')
      download('NeuroGrip-unassigned.json',{records:rows,summaries:old})
    }catch{status('无法读取旧库，请检查存储权限。')}
  }
  addEventListener('pageshow',refresh);addEventListener('storage',refresh)
  refresh()
})()
