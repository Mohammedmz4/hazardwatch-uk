// Only publish display fields. All queries are fixed and independent of requests.
const queries = {
  weather: 'SELECT kind,locations,status,available_utc FROM wx_health ORDER BY kind',
  environment: `SELECT h.kind,h.label,h.station,h.status,h.latest_utc,
      (SELECT reading FROM env_observations o WHERE o.measure=h.measure
       AND o.observed_utc=h.latest_utc ORDER BY o.id DESC LIMIT 1) AS reading,h.unit
    FROM env_health h ORDER BY h.kind,h.label`,
  floods: `SELECT s.status,s.fetched_utc,a.level,a.description
    FROM ea_status s LEFT JOIN ea_active a ON 1 ORDER BY a.level`
}

export async function snapshot(env) {
  const feeds = {}
  await Promise.all(Object.entries(queries).map(async ([name,sql])=>{
    try {
      const {results}=await env[name.toUpperCase()].prepare(sql).all()
      if (!Array.isArray(results)) throw Error()
      feeds[name]=results
    } catch {
      feeds[name]=null
      console.error('Collector query failed',name)
    }
  }))
  return {feeds,updated:new Date().toISOString()}
}

export default {
  async fetch(request,env,ctx) {
    const url=new URL(request.url)
    if(url.pathname!=='/feeds.json')return new Response('Not found',{status:404})
    if(request.method!=='GET')return new Response(null,{status:405,headers:{Allow:'GET'}})
    const cache=caches.default
    const key=new Request(new URL('/feeds.json',url.origin))
    const hit=await cache.match(key)
    if(hit)return hit
    const data=await snapshot(env)
    const ttl=Object.values(data.feeds).includes(null)?30:240
    const response=Response.json(data,{headers:{
      'Cache-Control':'public, max-age='+ttl,
      'X-Content-Type-Options':'nosniff'
    }})
    ctx.waitUntil(cache.put(key,response.clone()))
    return response
  }
}
