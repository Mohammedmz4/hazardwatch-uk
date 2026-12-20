// Read-only preflight. No Cloudflare account or database required.
import {normalise,requestURL} from './weather.mjs';
const time=Date.now();
for (const kind of ['model','station','forecast']) {
  try {
    const response=await fetch(requestURL(kind),{
      headers:{'User-Agent':'HazardWatch-UK/1.0 (London noncommercial research)'},
      signal:AbortSignal.timeout(20000)});
    if (!response.ok || response.status===204) throw Error('HTTP '+response.status);
    const data=await response.json();
    const rows=normalise(kind,data,time);
    console.log(kind,rows.length,'locations;',JSON.stringify(rows).length,'bytes;',JSON.stringify(rows[0]));
  } catch (error) {
    console.error(kind,error.message,error.cause?.code??'');
    process.exitCode=1;
  }
}
