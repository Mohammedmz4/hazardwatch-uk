import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import fs from 'node:fs';
import {candidates,bundle,selectGauges} from './check-environment.mjs';
import {collect,kinds,readings} from './environment.mjs';
const db=new DatabaseSync(':memory:');
const schema=fs.readFileSync(new URL('environment.sql',import.meta.url),'utf8');
db.exec(schema);
db.exec(schema);
const all=sql=>db.prepare(sql).all();
const bridge={
  prepare:sql=>({bind:(...args)=>()=>db.prepare(sql).run(...args)}),
  batch:async steps=>{
    db.exec('BEGIN');
    try {steps.forEach(step=>step());db.exec('COMMIT');}
    catch(e){db.exec('ROLLBACK');throw e;}
  }
};
const sites=kinds.map(kind=>{
  const m={'@id':'https://environment.data.gov.uk/flood-monitoring/id/measures/'+kind,
    parameter:kind==='groundwater'?'level':kind,qualifier:kind==='groundwater'?'Groundwater':'Stage',
    period:900,unitName:kind==='rainfall'?'mm':'m'};
  const station={label:'Site',stationReference:'A',lat:51.51,long:-0.1,measures:m};
  assert.equal(candidates([{...station,lat:54}],kind).length,0);
  return candidates([station],kind)[0];
});
assert.equal(candidates([{lat:51.5,long:0,measures:[]}],'level').length,0);
assert.throws(()=>bundle(sites.slice(1)));
assert.ok(bundle(sites).includes('"kind":"rainfall"'));
const now=Math.floor(Date.now()/3600000)*3600000;
let revised=false;
const fake=async url=>{
  const measure=url.split('/readings')[0];
  const rain=measure.endsWith('/rainfall');
  const items=Array.from({length:rain?4:1},(_,i)=>({
    measure,dateTime:new Date(now-i*900000).toISOString(),value:rain?(i===0&&revised?1:0.5):-0.1}));
  return Response.json({items});
};
await collect(bridge,sites,now,fake);
await collect(bridge,sites,now,fake);
assert.equal(all('SELECT * FROM env_health').length,4);
assert.equal(all('SELECT * FROM env_polls').length,1);
assert.equal(all('SELECT * FROM env_observations').length,7);
assert.equal(all('SELECT * FROM env_rain_hourly')[0].rain_mm,2);
revised=true;
await collect(bridge,sites,now+3600000,fake);
assert.equal(all('SELECT * FROM env_observations').length,8);
assert.equal(all('SELECT * FROM env_rain_hourly')[0].rain_mm,2.5);
assert.equal(all('SELECT * FROM env_readings').length,7);
const fail=async()=>new Response(null,{status:503});
await collect(bridge,sites,now+2*3600000,url=>url.includes('/flow/')?fail():fake(url));
assert.equal(all("SELECT * FROM env_health WHERE status='error'").length,1);
await collect(bridge,sites,now+10*3600000,fake);
assert.equal(all("SELECT * FROM env_health WHERE status='stale'").length,3);
await assert.rejects(collect(bridge,sites,now+11*3600000,fail));
assert.equal(all('SELECT * FROM env_observations').length,8);
await assert.rejects(readings(sites[0],now-1,fake));
revised=false;
await collect(bridge,sites,now+12*3600000,fake);
assert.equal(all('SELECT * FROM env_rain_hourly')[0].rain_mm,2);
assert.equal(all('SELECT * FROM env_observations').length,9);
db.exec("DELETE FROM env_observations WHERE measure='rainfall' AND observed_utc=(SELECT min(observed_utc) FROM env_observations WHERE measure='rainfall')");
assert.equal(all('SELECT * FROM env_rain_hourly')[0].rain_mm,null);
console.log('Combined gauge tests passed');

const wells=Array.from({length:4},(_,i)=>({...sites[3],station:String(i),measure:'well'+i}));
const sampleWell=async site=>{
  if(site.station==='0')throw Error('No usable readings');
  return [[new Date(now-(3-Number(site.station))*72*3600000).toISOString(),1]];
};
assert.deepEqual((await selectGauges(wells,'groundwater',sampleWell,now)).map(s=>s.measure),['well3']);
assert.deepEqual((await selectGauges(wells.slice(0,3),'groundwater',sampleWell,now)).map(s=>s.measure),['well2']);
assert.deepEqual(await selectGauges(wells.slice(0,1),'groundwater',sampleWell,now),[]);
assert.deepEqual(await selectGauges(wells.slice(1,3),'rainfall',sampleWell,now),[]);
console.log('Discovery fallback checks passed');
