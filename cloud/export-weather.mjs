// Open-Meteo CC BY 4.0. Preserve request and availability times for replay.
import {points} from './weather.mjs';
import {execFileSync} from 'node:child_process';
import {mkdirSync, writeFileSync, renameSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const columns = ['day','borough','issued_utc','available_utc','forecast_rain_mm','forecast_max_c','forecast_gust_ms'];
const boroughs = new Set(points.map(p => p[0]));
export function csv(rows) {
  if (!rows.length) throw Error('No forecasts collected yet. Check wx_health after the next weather poll.');
  const groups = new Map();
  for (const r of rows) {
    const key = [r.issued_utc,r.available_utc,r.day].join('/');
    const seen = groups.get(key) ?? new Set();
    if (!boroughs.has(r.borough) || seen.has(r.borough) ||
        !/^\d{4}-\d\d-\d\d$/.test(r.day) || new Date(r.day).toISOString().slice(0,10)!==r.day ||
        ![r.issued_utc,r.available_utc].every(t => typeof t==='string' && new Date(t).toISOString()===t) ||
        r.available_utc < r.issued_utc || !columns.slice(4).every(c => Number.isFinite(r[c])) ||
        r.forecast_rain_mm < 0 || r.forecast_gust_ms < 0) throw Error('Invalid forecast row for '+key);
    seen.add(r.borough);
    groups.set(key,seen);
  }
  for (const [key,seen] of groups)
    if (seen.size!==boroughs.size) throw Error('Incomplete London coverage for '+key);
  return [columns.join(','), ...rows.map(r => columns.map(c=>r[c]).join(','))].join('\n')+'\n';
}

export const query = `SELECT ${columns.join(',')} FROM wx_forecasts
    WHERE slot_utc IN (SELECT slot_utc FROM wx_batches WHERE kind='forecast'
      ORDER BY slot_utc DESC LIMIT 4) ORDER BY day,borough,available_utc`;

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const result = execFileSync('npx',['--yes','wrangler@4','d1','execute','hazardwatch-weather',
    '--remote','--json','--command',query],{maxBuffer:4*1024*1024,stdio:['ignore','pipe','inherit']});
  const [{results}] = JSON.parse(result);
  const content = csv(results);
  mkdirSync('data/weather',{recursive:true});
  const file = 'data/weather/recent.csv';
  const tmp = file+'.'+process.pid;
  writeFileSync(tmp,content,{flag:'wx'});
  renameSync(tmp,file);
  console.log(results.length,'forecast rows across',boroughs.size,'London boroughs saved to',file);
}
