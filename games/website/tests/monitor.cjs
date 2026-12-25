const assert=require('node:assert/strict'),run=require('../games/shared/monitor.js')
function pair(i,x){
 return ['balloon_flight','rhythm_training'].map((gameId,j)=>({gameId,id:i+'-'+j,source:'sim',userId:'a',finished:true,startedAt:new Date(2025,0,1+i,12).toISOString(),result:{version:'FT-1',metrics:(j?x.slice(3):x.slice(0,3)).map(value=>({value}))}}))
}
const base=[9,8,20,60,60,60,0,0],bad=[99,90,80,350,350,350,80,80]
const rows=[...pair(0,base),...pair(1,bad),...pair(2,bad),...pair(3,bad)]
const calc=r=>run(r,'a','sim').days
assert(calc(rows)[3].confirmedScore>4.27)
assert.equal(calc([...rows,...rows]).length,4)
assert.equal(calc(rows.slice(0,-1)).at(-1).missing.length,1)
assert.equal(calc([...rows,...pair(5,bad)]).at(-1).confirmedScore,0)
assert.equal(run(rows,'b','sim').days.length,0)
assert.equal(run(rows,'a','sensor').days.length,0)
console.log('PASS pairing, isolation, gap, confirmation')
if(process.argv[2]){
 const buf=require('fs').readFileSync(process.argv[2]),x=new Float64Array(buf.buffer,buf.byteOffset,buf.length/8)
 let max=0,alerts=0
 for(let j=0;j<x.length;j+=540){
  const series=[]
  for(let i=j;i<j+540;i+=9)series.push(...pair((i-j)/9,Array.from(x.slice(i,i+8))))
  calc(series).forEach((d,k)=>{
   const expected=x[j+9*k+8],v=d.confirmedScore??0
   max=Math.max(max,Math.abs(v-expected))
   assert.equal(v>4.270103261458235,expected>4.270103261458235)
   if(v>4.270103261458235)alerts++
  })
 }
 assert(max<1e-8)
 console.log(x.length/9,max,alerts)
}
