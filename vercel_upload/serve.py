#!/usr/bin/env python3
"""Run the slide tool on your own PC:   python serve.py     (or double-click start-local.bat)

It serves this folder at http://localhost:8787/ and provides the same image helper as the Vercel function (/api/image?url=...),
so the Sheet to MCQ segment can download image links and embed them in the PPTX. Standard library only.
Add more allowed image sites with the environment variable IMAGE_PROXY_HOSTS="a.com,b.com".
"""
import os, sys, json, re, threading, webbrowser, urllib.request, urllib.error, urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

PORT = int(os.environ.get('PORT', '8787'))
ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_BYTES = 25 * 1024 * 1024
TIMEOUT = 25
EXTRA = [h.strip().lower() for h in os.environ.get('IMAGE_PROXY_HOSTS', '').split(',') if h.strip()]


def host_allowed(h):
    h = (h or '').lower()
    return h in ('cdn.10minuteschool.com', 'drive.google.com', 'docs.google.com', 'drive.usercontent.google.com') or h.endswith('.googleusercontent.com') or h in EXTRA


def direct(u):
    m = re.search(r'drive\.google\.com/file/d/([^/?#]+)', u) or re.search(r'drive\.google\.com/(?:open|uc)\?(?:[^#]*&)?id=([^&#]+)', u)
    return 'https://drive.usercontent.google.com/download?id=%s&export=download' % m.group(1) if m else u


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def fetch_image(raw):
    """-> (status, content_type, body_bytes) or (status, None, error message)"""
    try:
        url = direct(raw)
        p = urllib.parse.urlparse(url)
        if p.scheme not in ('http', 'https'):
            return 400, None, 'not a web link'
    except Exception:
        return 400, None, 'not a valid web link'
    if not host_allowed(p.hostname):
        return 403, None, 'this site (%s) is not allowed by the image helper' % p.hostname
    try:
        for _ in range(6):
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; SlideToolImageHelper/1.0)', 'Accept': 'image/*,*/*;q=0.5'})
            try:
                r = OPENER.open(req, timeout=TIMEOUT)
            except urllib.error.HTTPError as e:
                if 300 <= e.code < 400 and e.headers.get('Location'):
                    url = urllib.parse.urljoin(url, e.headers['Location'])
                    if not host_allowed(urllib.parse.urlparse(url).hostname):
                        return 403, None, 'the link redirects to a site that is not allowed (%s)' % urllib.parse.urlparse(url).hostname
                    continue
                if e.code in (401, 403):
                    return 502, None, 'access denied (HTTP %d) - the image must be shared publicly ("anyone with the link")' % e.code
                if e.code == 404:
                    return 502, None, 'image not found (HTTP 404) - the link is broken'
                return 502, None, 'the site answered HTTP %d' % e.code
            ct = (r.headers.get('Content-Type') or '').split(';')[0].strip().lower()
            if not ct.startswith('image/'):
                return 502, None, 'the link is not an image (%s) - for Google Drive it must be shared publicly' % (ct or 'unknown type')
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                return 413, None, 'image is larger than %d MB' % (MAX_BYTES // 1048576)
            if not body:
                return 502, None, 'the image is empty'
            return 200, ct, body
        return 502, None, 'too many redirects'
    except urllib.error.URLError as e:
        reason = getattr(e, 'reason', e)
        return 504, None, 'download timed out' if 'timed out' in str(reason).lower() else 'could not download the image (%s)' % reason
    except Exception as e:
        return 504, None, 'could not download the image (%s)' % e


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS'); self.end_headers()

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path == '/api/image':
            q = urllib.parse.parse_qs(p.query)
            if 'ping' in q:
                self.send_response(200); self._cors(); self.send_header('Content-Type', 'text/plain'); self.end_headers(); self.wfile.write(b'ok'); return
            status, ct, body = fetch_image((q.get('url') or [''])[0])
            self.send_response(status); self._cors()
            if status == 200:
                self.send_header('Content-Type', ct); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', 'public, max-age=86400')
            else:
                body = json.dumps({'error': body}, ensure_ascii=False).encode('utf8'); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        return super().do_GET()

    def end_headers(self):
        if not self.path.startswith('/api/'):
            self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write('  ' + (fmt % args) + '\n')


if __name__ == '__main__':
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    url = 'http://localhost:%d/' % PORT
    print('Slide tool running at ' + url + '   (close this window or press Ctrl+C to stop)')
    if '--no-browser' not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
