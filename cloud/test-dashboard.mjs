import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {readFileSync} from 'node:fs'
import worker from './dashboard.mjs'

const env={}
for (const [binding,schema] of Object.entries({WEATHER:'weather',ENVIRONMENT:'environment',FLOODS:'d1'})){
  const db=new DatabaseSync(':memory:')
  db.exec(readFileSync(new URL(schema+'.sql',import.meta.url),'utf8'))
  if(binding==='ENVIRONMENT'){
    db.exec(`INSERT INTO env_sites VALUES('x','level','id','Test',51,0,'m',900,'Stage');
      INSERT INTO env_polls VALUES('slot',strftime('%Y-%m-%dT%H:%M:%fZ','now'),'[["x","test","fresh","hidden"]]');
      INSERT INTO env_observations(measure,observed_utc,reading) VALUES('x','test',1),('x','test',2);`)
  }
  env[binding]={prepare:sql=>({all:()=>({results:db.prepare(sql).all()})})}
}
let cache=new Map()
globalThis.caches={default:{match:k=>cache.get(k.url)?.clone(),put:(k,v)=>cache.set(k.url,v)}}
const call=(path,method='GET')=>worker.fetch(new Request('https://example.org'+path,{method}),env,{waitUntil(){}})
assert.equal((await call('/private')).status,404)
assert.equal((await call('/feeds.json','POST')).status,405)
const result=await (await call('/feeds.json')).json()
assert.equal(result.feeds.weather.length,3)
assert.equal(result.feeds.environment[0].reading,2)
assert.deepEqual(result.feeds.floods,[])
assert(!JSON.stringify(result).includes('hidden'))
delete env.WEATHER
assert.deepEqual(await (await call('/feeds.json?x=1')).json(),result)
cache.clear()
const degraded=await (await call('/feeds.json')).json()
assert.equal(degraded.feeds.weather,null)
assert.equal(degraded.feeds.environment.length,1)
console.log('Public D1 queries, request paths, cache and isolated failure passed')
