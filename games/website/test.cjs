const {calc,parse}=require('./games/shared/ft.js'),fs=require('fs'),assert=require('assert/strict')
const chart=()=>[0,3,5,9,11,14,18,20,22].map((n,i)=>({at:n*60000/72,duration:i%3==2?120000/72:0}))
const samples=Array.from({length:70},(_,i)=>[(i+1)*50,i<10?.75:.5])
const b={game_id:'balloon_flight',samples}
const r={game_id:'rhythm_training',notes:chart(),samples:Array.from({length:417},(_,i)=>{
const t=i*50-400
return [t,chart().some((n,j)=>j!==1&&t>=n.at+40&&t<n.at+(n.duration||180)+100)?.6:0]})}
for(const [k,d] of Object.entries({balloon:b,rhythm:r})){
const csv='time_ms,normalized_force\n'+d.samples.join('\n')
fs.writeFileSync(k+'.csv',csv)
const a=calc(parse(csv,d.game_id,chart))
assert.deepEqual(a,calc(d))
console.log(k,a.score,a.metrics.map(m=>m.value))
assert.throws(()=>calc({...d,finished:false}))
assert.throws(()=>calc({...d,samples:d.samples.slice(10)}))
}
assert.equal(calc({...b,samples:samples.slice(0,60).map(([t])=>[t,.5])}).score,100)
assert.equal(calc(r).metrics[3].value,100/9)
assert.equal(calc(r).metrics[4].value,0)
assert.equal(calc({...r,samples:r.samples.map(([t])=>[t,0])}).score,0)
assert.throws(()=>calc({...b,samples:[[0,2],...samples]}))
