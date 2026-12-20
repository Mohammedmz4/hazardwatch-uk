import {csv,query} from './export-weather.mjs';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import fs from 'node:fs';
import worker,{points,daily,hourly,requestURL,normalise,collect} from './weather.mjs';

const file = f=>fs.readFileSync(new URL(f,import.meta.url),'utf8');
const db = new DatabaseSync(':memory:');
db.exec(file('weather.sql'));
db.exec(file('weather.sql'));
const bridge={prepare:sql=>({bind:(...args)=>({first:async()=>db.prepare(sql).get(...args),run:async()=>({meta:db.prepare(sql).run(...args)})})})};
const time=Date.parse('2026-03-28T12:07:00Z');
const list=sql=>db.prepare(sql).all();
const fields=[...new Set([...hourly,...daily])];
assert.equal(points.length,33);
assert.deepEqual(points.map(p=>p[0]),file('../reference/boroughs.csv').trim().split(/\r?\n/).slice(1).map(l=>l.split(',')[1]));
assert.equal(new URL(requestURL('forecast')).searchParams.get('latitude').split(',').length,33);
assert.equal(worker.fetch().status,404);
assert.equal(list("SELECT * FROM wx_health WHERE status='waiting'").length,3);
const units=Object.fromEntries(fields.map(key=>[key,key.startsWith('temperature')?'°C':key.startsWith('rain')?'mm':'m/s']));
function fake(forecast,t=time) {
  const key=forecast?'daily':'hourly';
  const names=forecast?daily:hourly;
  const times=forecast?Array.from({length:8},(_,i)=>new Date(t+i*86400000).toISOString().slice(0,10)):[Math.floor(t/3600000)*3600];
  return points.map(([,latitude,longitude],location_id)=>({
    latitude,longitude,location_id,[key+'_units']:units,
    [key]:{time:times,...Object.fromEntries(names.map(n=>[n,times.map(()=>4)]))}
  }));
}
const station=[{icaoId:'EGLL',obsTime:time/1000-1200,temp:6,wspd:7,wdir:'VRB'}];
const deliver=data=>async()=>Response.json(data);
await collect(bridge,'model',time,deliver(fake(false)));
await collect(bridge,'station',time,deliver(station));
await collect(bridge,'forecast',time,deliver(fake(true)));
await collect(bridge,'forecast',time,deliver(fake(true)));
const next=time+21600000;
await collect(bridge,'forecast',next,deliver(fake(true,next)));
assert.equal(list('SELECT * FROM wx_hourly').length,33);
const forecasts=list(query);
assert.equal(csv(forecasts).trim().split('\n').length,463);
assert.throws(()=>csv([]),/No forecasts/);
assert.throws(()=>csv(forecasts.slice(1)),/Incomplete/);
assert.throws(()=>csv([...forecasts, forecasts[0]]),/Invalid/);
assert.throws(()=>csv([{...forecasts[0],forecast_rain_mm:null}]),/Invalid/);
assert.equal(list("SELECT * FROM wx_forecasts WHERE day='2026-03-29'").length,66);
assert.equal(list('SELECT * FROM wx_stations')[0].direction,'VRB');
assert.throws(()=>normalise('station',station,time+10800000));
assert.throws(()=>normalise('forecast',fake(true).slice(1),time));
const invalid=fake(false);
invalid[2].hourly.rain[0]=null;
await assert.rejects(collect(bridge,'model',next,deliver(invalid)));
await assert.rejects(collect(bridge,'station',next,async()=>new Response(null,{status:429})));
assert.equal(list('SELECT * FROM wx_errors').length,2);
assert.equal(list('SELECT * FROM wx_batches').length,4);
const sample=db.prepare("INSERT INTO wx_batches(kind,slot_utc,requested_utc,payload) VALUES('station',?,?,?)");
for (let i=0;i<20;i++){
  const t=Date.parse('2026-03-29T00:00Z')+i*3600000;
  const reports=normalise('station',[{icaoId:'EGLL',obsTime:t/1000,temp:i}],t);
  sample.run(new Date(t).toISOString(),new Date(t).toISOString(),JSON.stringify(reports));
}
db.exec("UPDATE wx_batches SET available_utc=slot_utc WHERE kind='forecast'");
assert.equal(list('SELECT * FROM wx_daily_accuracy')[0].absolute_error_c,15);
db.exec("UPDATE wx_batches SET available_utc='2026-03-29T12:00:00Z' WHERE kind='forecast'");
assert.equal(list('SELECT * FROM wx_daily_accuracy').length,0);
assert.equal(normalise('station',[{icaoId:'EGLL',obsTime:Date.parse('2026-06-01T23:30Z')/1000,temp:13}],Date.parse('2026-06-02T00:00Z'))[0][8],'2026-06-02');
db.exec(file('weather-check.sql'));
const start=Date.parse('2026-07-04T13:07Z');
const originalNow=Date.now,originalFetch=globalThis.fetch;
let attempts=0;
try {
  let tick=start;
  Date.now=()=>tick;
  globalThis.fetch=async url=>{
    if (url.includes('aviationweather')) return new Response(null,{status:503});
    const forward=url.includes('daily=');
    if (forward) attempts++;
    return Response.json(fake(forward,tick));
  };
  for (const offset of [0,1,5]){
    tick=start+offset*3600000;
    await assert.rejects(worker.scheduled({scheduledTime:tick},{DB:bridge}),/503/);
  }
  assert.equal(attempts,2);
  assert.equal(list("SELECT * FROM wx_batches WHERE kind='model' AND slot_utc LIKE '2026-07-%'").length,3);
} finally {Date.now=originalNow;globalThis.fetch=originalFetch;}
console.log('Weather archive checks passed');
