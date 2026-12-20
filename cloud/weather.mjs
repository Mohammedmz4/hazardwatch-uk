// HazardWatch UK. Open-Meteo CC BY 4.0, NOAA Aviation Weather Center METAR.
// Representative points from ONS May 2024 London boundaries. Non-commercial research.
export const points = [
  ["CITY OF LONDON",51.516,-0.0941],
  ["BARKING AND DAGENHAM",51.5556,0.1507],
  ["BARNET",51.6119,-0.2105],
  ["BEXLEY",51.4606,0.144],
  ["BRENT",51.5648,-0.2764],
  ["BROMLEY",51.3669,0.0618],
  ["CAMDEN",51.543,-0.1626],
  ["CROYDON",51.3545,-0.0639],
  ["EALING",51.5251,-0.3143],
  ["ENFIELD",51.6484,-0.0815],
  ["GREENWICH",51.4677,0.0485],
  ["HACKNEY",51.5492,-0.0479],
  ["HAMMERSMITH AND FULHAM",51.4991,-0.2312],
  ["HARINGEY",51.5878,-0.1055],
  ["HARROW",51.5967,-0.3372],
  ["HAVERING",51.5589,0.2498],
  ["HILLINGDON",51.5425,-0.4438],
  ["HOUNSLOW",51.4622,-0.3794],
  ["ISLINGTON",51.547,-0.1017],
  ["KENSINGTON AND CHELSEA",51.5042,-0.2009],
  ["KINGSTON UPON THAMES",51.3815,-0.277],
  ["LAMBETH",51.4602,-0.1214],
  ["LEWISHAM",51.4534,-0.0126],
  ["MERTON",51.4103,-0.1882],
  ["NEWHAM",51.5313,0.0277],
  ["REDBRIDGE",51.5853,0.07],
  ["RICHMOND UPON THAMES",51.4405,-0.2881],
  ["SOUTHWARK",51.4651,-0.0689],
  ["SUTTON",51.3576,-0.1736],
  ["TOWER HAMLETS",51.515,-0.0358],
  ["WALTHAM FOREST",51.5979,-0.018],
  ["WANDSWORTH",51.4517,-0.1987],
  ["WESTMINSTER",51.5123,-0.1531],
];
export const hourly = ['temperature_2m','relative_humidity_2m','rain','pressure_msl',
  'wind_speed_10m','wind_direction_10m','wind_gusts_10m','cloud_cover'];
export const daily = ['temperature_2m_max','rain_sum','wind_gusts_10m_max'];
const stations = ['EGLL','EGLC','EGKB','EGWU'];
const HOUR = 3600000;
const iso = t => new Date(t).toISOString();
const hour = t => Math.floor(t/HOUR)*HOUR;
const londonDate = new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/London'});
const coordinates = {
  latitude:points.map(p=>p[1]).join(','), longitude:points.map(p=>p[2]).join(',')
};

export function requestURL(kind) {
  if (kind==='station') return 'https://aviationweather.gov/api/data/metar?format=json&ids='+stations.join(',');
  const fields = kind==='forecast'
    ? {daily:daily.join(','),timezone:'Europe/London',forecast_days:8}
    : {hourly:hourly.join(','),timezone:'GMT',forecast_hours:1,timeformat:'unixtime'};
  return 'https://api.open-meteo.com/v1/forecast?'+new URLSearchParams(
    {...coordinates,wind_speed_unit:'ms',temperature_unit:'celsius',precipitation_unit:'mm',...fields});
}

function check(ok, message) {
  if (!ok) throw Error(message);
}

function values(section, names, index) {
  return names.map(key=>{
    const value = section[key]?.[index];
    check(Number.isFinite(value),'Missing '+key);
    if (key.startsWith('wind_') || key.startsWith('rain')) check(value>=0,'Negative '+key);
    if (key==='cloud_cover' || key==='relative_humidity_2m') check(value>=0 && value<=100,'Invalid '+key);
    if (key==='wind_direction_10m') check(value<=360,'Invalid wind direction');
    return value;
  });
}

export function normalise(kind, data, time) {
  check(Array.isArray(data),'Expected an array');
  if (kind==='station') {
    const latest = new Map();
    for (const report of data) {
      const {icaoId,obsTime,temp,dewp,wdir,wspd,wgst,altim} = report;
      const at = obsTime*1000;
      if (!stations.includes(icaoId) || !Number.isFinite(temp) || !Number.isFinite(at)
          || at>time || time-at>2*HOUR) continue;
      if ((latest.get(icaoId)?.[1] ?? 0) < at)
        latest.set(icaoId,[icaoId,at,temp,dewp??null,wdir??null,wspd??null,wgst??null,altim??null]);
    }
    check(latest.size,'No recent station readings');
    return [...latest.values()].map(([id,at,...rest])=>[id,iso(at),...rest,londonDate.format(at)]);
  }
  const forward = kind==='forecast';
  const localMidnightLabel = Date.parse(londonDate.format(time)+'T00:00:00Z');
  const fields = forward ? daily : hourly;
  const section = forward ? 'daily' : 'hourly';
  check(data.length===points.length,'Incomplete borough coverage');
  return data.map((entry,i)=>{
    const [borough,lat,lon] = points[i];
    check(Math.abs(entry.latitude-lat)<0.18 && Math.abs(entry.longitude-lon)<0.18 &&
          (entry.location_id===undefined || entry.location_id===i),'Location mismatch');
    const series = entry[section];
    const units = entry[section+'_units'];
    check(units?.[fields[0]]==='°C' && units[fields[forward?1:2]]==='mm' &&
          units[fields[forward?2:6]]==='m/s','Unexpected units');
    const n = forward ? 8 : 1;
    check(series?.time?.length===n && fields.every(f=>series[f]?.length===n),'Incomplete timeseries');
    if (!forward) {
      check(series.time[0]*1000===hour(time),'Unexpected UTC hour');
      return [borough,entry.latitude,entry.longitude,...values(series,fields,0)];
    }
    // Advance civil date labels, independent of 23- and 25-hour London days.
    const days = [];
    for (let j=1;j<=7;j++) {
      const day = series.time[j];
      check(day===iso(localMidnightLabel+j*24*HOUR).slice(0,10),'Unexpected forecast day');
      days.push([day,...values(series,fields,j)]);
    }
    return [borough,entry.latitude,entry.longitude,days];
  });
}

export async function collect(db,kind,time,fetcher=fetch) {
  const slot = iso(hour(time));
  const started = iso(Date.now());
  try {
    const response = await fetcher(requestURL(kind),{
      headers:{'User-Agent':'HazardWatch-UK/1.0 (London noncommercial research)'},
      signal:AbortSignal.timeout(20000)});
    check(response.ok && response.status!==204,kind+' HTTP '+response.status);
    const rows = normalise(kind,await response.json(),time);
    const payload = JSON.stringify(rows);
    const result = await db.prepare(
      "INSERT INTO wx_batches(kind,slot_utc,requested_utc,payload) VALUES(?,?,?,?) ON CONFLICT(kind,slot_utc) DO NOTHING"
    ).bind(kind,slot,started,payload).run();
    console.log(kind,slot,rows.length,result.meta.changes?'saved':'already saved');
  } catch(error) {
    await db.prepare("INSERT INTO wx_errors(kind,slot_utc,reason) VALUES(?,?,?)")
      .bind(kind,slot,String(error.message).slice(0,160)).run();
    throw error;
  }
}

export default {
  async scheduled(event,env) {
    const time = event.scheduledTime;
    check(hour(time)===hour(Date.now()),'Delayed schedule outside collection hour');
    const jobs = ['model','station'];
    // Get a forecast at first deployment and retry a missing six-hour cycle next hour.
    const cycle = iso(Math.floor(time/(6*HOUR))*6*HOUR);
    const done = await env.DB.prepare(
      "SELECT 1 FROM wx_batches WHERE kind='forecast' AND slot_utc>=? LIMIT 1"
    ).bind(cycle).first();
    if (!done) jobs.push('forecast');
    const results = await Promise.allSettled(jobs.map(k=>collect(env.DB,k,time)));
    const failed = results.find(r=>r.status==='rejected');
    if (failed) throw failed.reason;
  },
  fetch() { return new Response('Scheduled collector only',{status:404}); }
};
