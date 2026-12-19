import assert from 'node:assert/strict';
import worker, {validate} from './floods.mjs';
assert.deepEqual(validate({items:[]}),[]);
for (const payload of [null,{}, {items:[],meta:{next:'more'}},{items:[{}]}]) {
  assert.throws(()=>validate(payload));
}
let saved;
const env = {DB:{prepare:()=>({bind:(...args)=>({run:async()=>{saved=args;}})})}};
globalThis.fetch = async()=>Response.json({items:[]});
await worker.scheduled({},env);
assert.equal(saved[1],'[]');
globalThis.fetch = async()=>new Response(null,{status:503});
await assert.rejects(worker.scheduled({},env));
assert.equal(worker.fetch().status,404);
