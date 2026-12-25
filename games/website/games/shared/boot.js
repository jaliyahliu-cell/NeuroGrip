(async function(){
 const query=new URLSearchParams(location.search),sid=query.get('session_id')
 const profile=new URLSearchParams(location.hash.slice(1)).get('profile')
 const owner=document.getElementById('ng-owner')
 try{
   if(profile!==null&&!/^[A-Za-z0-9_-]{1,32}$/.test(profile))throw Error('档案无效。')
   if(profile){
     document.body.classList.add('integrated')
     document.querySelector('.ng-user a').remove()
     document.querySelector('#use-emg').closest('label').removeAttribute('title')
     document.querySelector('#use-emg').closest('label').hidden=true
     document.querySelector('#emg-info').textContent='NG1 仅用握力 · G6 保留给台架'
   }
   if(sid){
     const res=await fetch('/api/games/config/'+encodeURIComponent(sid),{cache:'no-store'})
     if(!res.ok)throw Error('无法读取平台会话。')
     const config=await res.json()
     if(!String(config.user_id??'').trim()||config.game_id!==query.get('game')||(config.session_id&&config.session_id!==sid))throw Error('会话与游戏或用户不匹配。')
     if(profile&&profile!==config.user_id)throw Error('档案与训练会话不匹配。')
     NG.config=config
     NG.owner='platform:'+config.user_id
     owner.textContent='平台用户 '+config.user_id
   }else if(profile){
     NG.owner='platform:'+profile
     owner.textContent='平台用户 '+profile
   }else{
     const id=NG.active()
     NG.owner='local:'+id
     owner.textContent='本地档案 '+id.slice(-6)
     NG.profiles().then(m=>owner.textContent=m.get(id)||owner.textContent)
   }
   if(profile&&query.get('report')==='1'){
     document.body.classList.add('report-only')
     document.querySelector('a[href="../../demo.html"]').search='?platform=1'
     document.querySelector('#emg-info').textContent='模拟与 USB 分开统计 · 仅供工程演示'
   }
   NG.prefix='ng2:'+encodeURIComponent(NG.owner)+':'
   for(const name of ['ft','curve-db','recorder','app.bundle','ux-enhancements']){
     await new Promise((resolve,reject)=>{
       const script=document.createElement('script');script.src='./'+name+'.js'
       script.onload=resolve;script.onerror=()=>reject(Error('未能加载 '+name));document.head.append(script)
     })
   }
   document.querySelector('.app-shell')?.removeAttribute('inert')
 }catch(e){NG.status(e.message+' 请返回首页重试。');document.querySelectorAll('button').forEach(b=>b.disabled=true)}
})()
