// Environment Agency data. One current snapshot, independent of the LFB database.
const url = 'https://environment.data.gov.uk/flood-monitoring/id/floods?lat=51.5074&long=-0.1278&dist=35&_limit=500';

export function validate(data) {
  if (!Array.isArray(data?.items) || data.items.length >= 500 || data.meta?.next) {
    throw Error('Missing or truncated EA response');
  }
  const seen = new Set();
  return data.items.map(({floodAreaID, severityLevel, timeRaised, description}) => {
    if (!floodAreaID || seen.has(floodAreaID) || ![1,2,3,4].includes(severityLevel) || !timeRaised) {
      throw Error('Unexpected EA area or severity');
    }
    seen.add(floodAreaID);
    return {floodAreaID, severityLevel, timeRaised, description};
  });
}

export default {
  async scheduled(event, env) {
    const started = new Date().toISOString();
    const response = await fetch(url, {headers: {Accept:'application/json'},signal:AbortSignal.timeout(20000)});
    if (!response.ok) throw Error('EA response ' + response.status);
    const areas = validate(await response.json());
    await env.DB.prepare(`INSERT INTO ea_snapshot (id,fetched_utc,areas) VALUES(1,?,?)
      ON CONFLICT(id) DO UPDATE SET fetched_utc=excluded.fetched_utc,areas=excluded.areas
      WHERE excluded.fetched_utc > ea_snapshot.fetched_utc`)
      .bind(started,JSON.stringify(areas)).run();
    console.log('EA snapshot',started,areas.length);
  },
  fetch() { return new Response('Scheduled collector only', {status:404}); }
};
