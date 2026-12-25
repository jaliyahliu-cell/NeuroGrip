const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict')
function run(enabled,type){
 let saved,now=0
 const els={},get=id=>els[id]??={}
 const c={NG:{prefix:'test',owner:'test',status(){},store:{removeItem(){}}},performance:{now:()=>now},ngCurveDB:{record(d){saved=d;return true}},document:{getElementById:get,querySelectorAll:()=>[],addEventListener(){}},location:{},localStorage:{setItem(){}},setInterval(){},addEventListener(){}}
 for(const file of ['emg','recorder'])vm.runInNewContext(fs.readFileSync('games/shared/'+file+'.js','utf8'),c)
 const box=get('use-emg')
 assert.equal(box.checked,false)
 box.checked=enabled
 const r=c.NG.rec
 r.begin('balloon_flight','platform','abc','test')
 assert.ok(box.disabled)
 for(let i=0;i<100;i++){
 now=i*50;r.sample(now,.42,1)
 r.sensor({seq:i,emg:type==='missing'||(type==='drop'&&i>=80)?null:type==='flat'?0:i%2?.3:.5},.42)
 }
 r.finish({samples:[]},{score:80},{score:80})
 assert.ok(!box.disabled)
 if(!enabled)assert.ok(saved.sensorFrames.every(x=>!('emg' in x)))
 return saved
}
const a=run(false),b=run(true)
assert.equal(a.assessment.mode,'force')
assert.equal(b.assessment.mode,'force_emg')
assert.ok(Math.abs(b.assessment.bands[0].mean-.4)<1e-6)
assert.equal(JSON.stringify(a.fullSamples),JSON.stringify(b.fullSamples))
for(const t of ['missing','drop','flat'])assert.equal(run(true,t).assessment.mode,'force')
console.log('PASS optional EMG')
