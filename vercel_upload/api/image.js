// Vercel serverless function: GET /api/image?url=<image link>
// The tool's "Sheet to MCQ" segment needs the picture bytes so it can embed them in the PPTX. Browsers may not read images from
// other sites (e.g. cdn.10minuteschool.com sends no CORS header), so this function downloads the image on the server and returns it.
//   200  image bytes (Content-Type image/*)
//   4xx/5xx  JSON { "error": "<reason>" }   -> the tool shows it as "MCQ <n>: <field> picture not added - <reason>"
// Only the hosts below are allowed (so the function cannot be used as an open proxy). Add more with the env var IMAGE_PROXY_HOSTS="a.com,b.com".
// Vercel limits a function response to 4.5 MB, so larger images are refused with a clear message.

const MAX_BYTES = 4 * 1024 * 1024;
const TIMEOUT_MS = 25000;
const EXTRA = (process.env.IMAGE_PROXY_HOSTS || '').split(',').map(s => s.trim().toLowerCase()).filter(Boolean);

function hostAllowed(h) {
    h = String(h || '').toLowerCase();
    return h === 'cdn.10minuteschool.com' || h === 'drive.google.com' || h === 'docs.google.com' || h === 'drive.usercontent.google.com' ||
        h.endsWith('.googleusercontent.com') || EXTRA.includes(h);
}

// Google Drive "share" links -> a direct download address
function direct(u) {
    const m = /drive\.google\.com\/file\/d\/([^/?#]+)/.exec(u) || /drive\.google\.com\/(?:open|uc)\?(?:[^#]*&)?id=([^&#]+)/.exec(u);
    return m ? 'https://drive.usercontent.google.com/download?id=' + m[1] + '&export=download' : u;
}

function fail(res, code, msg) {
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.status(code).send(JSON.stringify({ error: msg }));
}

module.exports = async (req, res) => {
    if (req.method === 'OPTIONS') { res.setHeader('Access-Control-Allow-Origin', '*'); res.setHeader('Access-Control-Allow-Methods', 'GET, OPTIONS'); return res.status(204).end(); }
    const raw = (req.query && req.query.url) || '';
    if (req.query && req.query.ping) { res.setHeader('Access-Control-Allow-Origin', '*'); return res.status(200).send('ok'); }
    let target;
    try { target = new URL(direct(String(raw))); } catch (e) { return fail(res, 400, 'not a valid web link'); }
    if (target.protocol !== 'https:' && target.protocol !== 'http:') return fail(res, 400, 'not a web link');
    if (!hostAllowed(target.hostname)) return fail(res, 403, 'this site (' + target.hostname + ') is not allowed by the image helper');
    try {
        let url = target.toString(), r;
        for (let hop = 0; hop < 6; hop++) {
            const ctrl = new AbortController(); const t = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
            try { r = await fetch(url, { redirect: 'manual', signal: ctrl.signal, headers: { 'User-Agent': 'Mozilla/5.0 (compatible; SlideToolImageHelper/1.0)', 'Accept': 'image/*,*/*;q=0.5' } }); }
            finally { clearTimeout(t); }
            if (r.status >= 300 && r.status < 400 && r.headers.get('location')) {
                const next = new URL(r.headers.get('location'), url);
                if (!hostAllowed(next.hostname)) return fail(res, 403, 'the link redirects to a site that is not allowed (' + next.hostname + ')');
                url = next.toString(); continue;
            }
            break;
        }
        if (r.status === 401 || r.status === 403) return fail(res, 502, 'access denied (HTTP ' + r.status + ') - the image must be shared publicly ("anyone with the link")');
        if (r.status === 404) return fail(res, 502, 'image not found (HTTP 404) - the link is broken');
        if (!r.ok) return fail(res, 502, 'the site answered HTTP ' + r.status);
        const ct = (r.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
        if (!ct.startsWith('image/')) return fail(res, 502, 'the link is not an image (' + (ct || 'unknown type') + ') - for Google Drive it must be shared publicly');
        const len = parseInt(r.headers.get('content-length') || '0', 10);
        if (len > MAX_BYTES) return fail(res, 413, 'image is larger than ' + (MAX_BYTES / 1048576) + ' MB (' + (len / 1048576).toFixed(1) + ' MB)');
        const buf = Buffer.from(await r.arrayBuffer());
        if (buf.length > MAX_BYTES) return fail(res, 413, 'image is larger than ' + (MAX_BYTES / 1048576) + ' MB (' + (buf.length / 1048576).toFixed(1) + ' MB)');
        if (!buf.length) return fail(res, 502, 'the image is empty');
        res.setHeader('Access-Control-Allow-Origin', '*');
        res.setHeader('Content-Type', ct);
        res.setHeader('Cache-Control', 'public, max-age=86400');
        return res.status(200).send(buf);
    } catch (e) {
        return fail(res, 504, e && e.name === 'AbortError' ? 'download timed out' : 'could not download the image (' + ((e && e.message) || 'network error') + ')');
    }
};
