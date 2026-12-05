const ALBUMS = new Set([
  '_dFytGXX6koo-d7WOM1mhUFsiF_M0LmkSoCA-ozA',
  '_ddZtGxQHC4kS3yFINQf6h2JWVmi7Sl-3S6k7F_g',
  '_dwbtGaQX2J7natZYtzud6PjpR1cAcADIoXtS7-g',
  '_dNJtGBxRzC-d97Uukn2ypWcfYAuDeCnoTruDQQg',
]);
const BASE = 'https://www.szwego.com';
export async function onRequestGet({ request, env }) {
  if (!env.SZWEGO_COOKIE) return Response.json({ ok:false, error:'SZWEGO_COOKIE missing' }, { status:500 });
  const u = new URL(request.url);
  const album = u.searchParams.get('album') || '';
  if (!ALBUMS.has(album)) return Response.json({ ok:false, error:'album not allowed' }, { status:403 });
  const op = u.searchParams.get('op');
  let target;
  let init;
  if (op === 'tag_items') {
    const tag = u.searchParams.get('tag') || '';
    const ts = u.searchParams.get('ts') || '';
    target = `${BASE}/album/personal/all?searchValue=&searchImg=&startDate=&endDate=`
      + `&transLang=zh&requestDataType=&slipType=0&timestamp=${encodeURIComponent(ts)}`
      + `&tagUnion=false&albumId=${album}&auditPassword=`;
    init = {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ tagList: JSON.stringify([tag]) }).toString(),
    };
  } else if (op === 'tags') {
    target = `${BASE}/commodity/tags?albumId=${album}&transLang=zh&hasVideo=0&hideUncategorized=true`;
  } else if (op === 'items') {
    const ts = u.searchParams.get('ts') || '-1';
    target = `${BASE}/album/personal/all?albumId=${album}&noCache=0&timestamp=${ts}&kuikly_version=5630&transLang=zh`;
  } else return new Response('not found', { status:404 });
  try {
    const r = await fetch(target, { ...(init || {}), headers: {
      ...((init && init.headers) || {}),
      cookie: env.SZWEGO_COOKIE,
      referer: 'https://www.szwego.com/',
      origin: 'https://www.szwego.com',
      'user-agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/126 Mobile Safari/537.36',
      accept: 'application/json, text/plain, */*',
    }, signal: AbortSignal.timeout(20000) });
    const text = await r.text();
    return new Response(text, { status:r.status, headers:{ 'content-type':'application/json; charset=utf-8', 'access-control-allow-origin':'*' } });
  } catch (e) {
    return Response.json({ ok:false, error:String(e) }, { status:502 });
  }
}
