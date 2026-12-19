// Smoke test the generated inline controls and SVG paths without external packages.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import vm from 'node:vm';
class Element {
  constructor(){this.value='';this.options=[];this.selectedIndex=0;}
  replaceChildren(){this.options=[]}
  append(child){this.options.push(child)}
  add(child){this.append(child)}
  setAttribute(attr,value){this[attr]=value}
  get selectedOptions(){return this.options.filter(opt=>opt.value===this.value)}
}
class Option {constructor(text,value){this.text=text;this.value=value}}
const dom={},svg=new Element();
const document={getElementById:id=>dom[id]??=new Element(),querySelector:()=>svg,createElement:()=>new Element(),createElementNS:()=>new Element()};
document.getElementById('scale').value='grid';
const html=fs.readFileSync('data/phase3/report/map.html','utf8');
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document,Option},{timeout:5000});
for(const scale of dom.scale.options.length ? ['grid','boroughs'] : ['grid']){
  dom.scale.value=scale;
  dom.scale.onchange();
  for(const {value} of dom.metric.options){
    dom.metric.value=value;
    dom.metric.onchange();
    assert(svg.options.length>0);
    assert(svg.options.every(p=>p.d.startsWith('M')&&!p.d.includes('NaN')));
    svg.options[0].onclick();
    assert(dom.number.textContent);
  }
  console.log('Map controls validated', scale);
}
