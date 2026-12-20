// HazardWatch UK · Environment Agency flood-monitoring API · Open Government Licence v3.
// This file is bundled with the selected public gauge list by check-environment.mjs.
const gauges = []; // GENERATED
export const root = 'https://environment.data.gov.uk/flood-monitoring';
export const kinds = ['level','rainfall','flow','groundwater'];
export const freshness = {level:3,rainfall:6,flow:6,groundwater:48};
const hour = 3600000;
export async function items(url, fetcher=fetch) {
  const response = await fetcher(url,{headers:{Accept:'application/json'},signal:AbortSignal.timeout(20000)});
  if (!response.ok) throw Error('EA HTTP '+response.status);
  const body = await response.json();
  if (!Array.isArray(body.items)) throw Error('EA response missing items');
  return body.items;
}

export async function readings(site, now, fetcher=fetch) {
  if (!/^[A-Za-z0-9_.~-]+$/.test(site.measure)) throw Error('Invalid measure identifier');
  const values=await items(root+'/id/measures/'+site.measure+'/readings?_sorted&_limit=16',fetcher);
  const result = new Map();
  for (const row of values) {
    const t=Date.parse(row.dateTime);
    const measure=typeof row.measure==='string'?row.measure:row.measure?.['@id'];
    if (!Number.isFinite(t) || !/(Z|[+-]\d\d:\d\d)$/.test(row.dateTime) || t>now
        || !Number.isFinite(row.value) || (site.kind==='rainfall' && row.value<0)
        || measure?.split('/').pop()!==site.measure) continue;
    if (result.has(t) && result.get(t)!==row.value) throw Error('Conflicting EA reading');
    result.set(t,row.value);
  }
  if (!result.size) throw Error('No usable readings');
  return [...result].sort((a,b)=>b[0]-a[0]).map(([t,v])=>[new Date(t).toISOString(),v]);
}

export async function collect(db,sites,now,fetcher=fetch) {
  if (!sites.length || sites.length>16) throw Error('Run check-environment.mjs to build the Worker first');
  const slot=new Date(Math.floor(now/hour)*hour).toISOString();
  const updates=[], health=[];
  // Keep a failed or delayed gauge isolated from the other series.
  for(let i=0;i<sites.length;i+=4) {
    await Promise.all(sites.slice(i,i+4).map(async site=>{
      try {
        const rows=await readings(site,now,fetcher);
        const latest=rows[0][0];
        const status=now-Date.parse(latest)>freshness[site.kind]*hour?'stale':'fresh';
        updates.push(...rows.map(([ts,v])=>[site.measure,ts,v]));
        health.push([site.measure,latest,status,null]);
      } catch (e) {
        health.push([site.measure,null,'error',String(e.message).slice(0,120)]);
      }
    }));
  }
  const insert=(sql,data)=>db.prepare(sql).bind(JSON.stringify(data));
  await db.batch([
    insert(`INSERT OR IGNORE INTO env_sites(measure,kind,station,label,lat,lon,unit,period_s,qualifier)
      SELECT json_extract(value,'$.measure'),json_extract(value,'$.kind'),json_extract(value,'$.station'),
      json_extract(value,'$.label'),json_extract(value,'$.lat'),json_extract(value,'$.lon'),
      json_extract(value,'$.unit'),json_extract(value,'$.period'),json_extract(value,'$.qualifier') FROM json_each(?)`,sites),
    insert(`INSERT INTO env_observations(measure,observed_utc,reading)
      SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]') FROM json_each(?) AS j
      WHERE json_extract(j.value,'$[2]') IS NOT (
        SELECT reading FROM env_observations
        WHERE measure=json_extract(j.value,'$[0]') AND observed_utc=json_extract(j.value,'$[1]')
        ORDER BY id DESC LIMIT 1)`,updates),
    db.prepare(`INSERT INTO env_polls(slot_utc,details) VALUES(?,?)
      ON CONFLICT(slot_utc) DO UPDATE SET details=excluded.details, recorded_utc=excluded.recorded_utc`)
      .bind(slot,JSON.stringify(health))
  ]);
  const issues=health.filter(row=>row[2]!=='fresh');
  console.log('Environment',slot,health.length,'gauges',issues.length,'issues');
  if (issues.length) console.warn(JSON.stringify(issues));
  if (health.every(row=>row[2]==='error')) throw Error('All gauges failed');
}

export default {
  async scheduled(event,env) {
    await collect(env.DB,gauges,Date.now());
  },
  fetch(){return new Response('Scheduled collector only',{status:404});}
};
