// Exercise generated dashboard controls with a minimal DOM and a simulated poll.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
class Element {
 constructor(text,value=''){
   Object.assign(this,{textContent:text,value,children:[],style:{},classList:{toggle(){}}})
 }
 append(n){this.children.push(n)}
 add(n){if(!this.children.length)this.value=n.value;this.append(n)}
 replaceChildren(){this.children=[]}
 setAttribute(key,value){this[key]=value}
 scrollIntoView(){}
}
const nodes={},document={createElement:()=>new Element(),createElementNS:()=>new Element(),
 getElementById:id=>nodes[id]??=new Element()}
const script=fs.readFileSync(process.argv[2]||'data/london/index.html','utf8').split('<script>')[1].split('</script>')[0]
let poll
vm.runInNewContext(script.replace('"refresh": false','"refresh": true'),{
 document,Option:Element,location:{protocol:process.argv[2]?'https:':'http:'},AbortSignal,
 fetch:async()=>({ok:true,json:async()=>({updated:'2026-12-20T19:00:00Z',feeds:{weather:[{status:'fresh'}]}})}),
 setTimeout:fn=>{poll=fn}
})
assert.equal(nodes.map.children.length,33)
assert(nodes.map.children.every(n=>n.d.startsWith('M')))
nodes.map.children[1].onclick()
const selected=nodes.focus.textContent.split(' · ')[0]
for (const option of nodes.task.children){
 nodes.task.value=option.value
 nodes.task.oninput()
 assert.equal(nodes.focus.textContent.split(' · ')[0],selected)
}
nodes.search.value='barnet'
nodes.search.oninput()
assert.equal(nodes.chart.children.length,1)
nodes.chart.children[0].onclick()
assert.match(nodes.focus.textContent,/Barnet.*%/)
nodes.feeds.children[0].open=true
await new Promise(resolve=>setImmediate(resolve))
assert.equal(typeof poll,'function')
assert.equal(nodes.feeds.children[0].open,true)
assert.match(nodes.feeds.children[0].children[0].textContent,/fresh/)
assert.match(nodes.focus.textContent,/Barnet.*%/)
console.log('London map, search, model switching and simulated refresh passed')
