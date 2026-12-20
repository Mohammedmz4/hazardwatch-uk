import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
import {root,items,readings,kinds,freshness} from './environment.mjs';

const centre=[51.5074,-0.1278];
const many=v=>Array.isArray(v)?v:v?[v]:[];
export function candidates(stations,kind) {
  const found=[];
  for(const site of stations) {
    const lat=Number(site.lat),lon=Number(site.long);
    const north=(lat-centre[0])*111.2,east=(lon-centre[1])*69.2;
    const distance=Math.hypot(north,east);
    if (!Number.isFinite(distance) || distance>35) continue;
    for (const m of many(site.measures)){
      const measure=m['@id']?.split('/').pop();
      const qualifier=String(m.qualifier??'');
      const isGround=/groundwater/i.test(qualifier+' '+measure);
      if (kind==='groundwater' ? !isGround :
          (isGround || m.parameter!==kind || (kind==='level' && !/^stage$/i.test(qualifier)))) continue;
      if (!measure || !m.unitName || !site.stationReference || !(Number(m.period)>0)) continue;
      if (kind==='rainfall' && (Number(m.period)!==900 || m.unitName!=='mm')) continue;
      if (kind!=='groundwater' && Number(m.period)>3600) continue;
      found.push({kind,measure,station:String(site.stationReference),label:String(site.label??site.stationReference),
        lat,lon,unit:m.unitName,period:Number(m.period),qualifier,distance});
    }
  }
  return found.sort((a,b)=>a.distance-b.distance || a.measure.localeCompare(b.measure));
}

async function discover(kind) {
  const params=new URLSearchParams({lat:centre[0],long:centre[1],dist:35,_limit:500});
  if (kind==='groundwater') params.set('qualifier','Groundwater');
  else params.set('parameter',kind);
  const stations=await items(root+'/id/stations?'+params);
  const options=candidates(stations,kind);
  const selected=[],now=Date.now();
  for(const site of options.slice(0,12)){
    if (selected.some(g=>g.station===site.station)) continue;
    try{
      const rows=await readings(site,now);
      if (now-Date.parse(rows[0][0])>freshness[kind]*3600000) continue;
      const {distance,...gauge}=site;
      selected.push(gauge);
      console.log(kind,site.label,site.measure,rows[0][0],rows[0][1],site.unit);
      if (selected.length===3) break;
    } catch(e) {console.warn(kind,site.measure,e.message);}
  }
  console.log(kind,stations.length,'stations returned,',options.length,'eligible,',selected.length,'selected');
  if (!selected.length && stations.length) console.log('Example series:',JSON.stringify(many(stations[0].measures)[0])?.slice(0,400));
  return selected;
}

export function bundle(sites) {
  const source=fs.readFileSync(new URL('environment.mjs',import.meta.url),'utf8');
  if (!kinds.every(k=>sites.some(s=>s.kind===k))) throw Error('Missing feed. No Worker generated.');
  return source.replace('const gauges = []; // GENERATED',()=> 'const gauges = '+JSON.stringify(sites)+';');
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const sites=[];
  for(const k of kinds){
    try{sites.push(...await discover(k));}catch(e){console.error(k,e.message,e.cause?.code??'');}
  }
  try {
    const worker=bundle(sites);
    fs.mkdirSync('data/environment',{recursive:true});
    fs.writeFileSync('data/environment/worker.mjs',worker);
    fs.writeFileSync('data/environment/stations.json',JSON.stringify(sites,null,2));
    console.log('Ready: data/environment/worker.mjs');
  } catch(e){console.error(e.message);process.exitCode=1;}
}
