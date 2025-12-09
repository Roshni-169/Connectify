import re
import sys
import urllib.request
import urllib.parse
import http.cookiejar

BASE = 'http://127.0.0.1:5002'
LOGIN = BASE + '/login'
FEED = BASE + '/feed'

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def get_csrf(html):
    m = re.search(r'name=["\']csrf_token["\']\s+value=["\']([^"']+)["\']', html)
    return m.group(1) if m else None

try:
    print('GET', LOGIN)
    r = opener.open(LOGIN, timeout=5)
    html = r.read().decode('utf-8', 'replace')
    csrf = get_csrf(html)
    print('CSRF:', csrf)

    data = {
        'username': 'john_doe',
        'password': 'password123',
        'csrf_token': csrf
    }
    encoded = urllib.parse.urlencode(data).encode('utf-8')
    req = urllib.request.Request(LOGIN, data=encoded, headers={
        'Content-Type': 'application/x-www-form-urlencoded'
    })
    print('POSTing login')
    resp = opener.open(req, timeout=5)
    final_url = resp.geturl()
    print('After login URL:', final_url)

    # now request feed
    print('GET', FEED)
    r2 = opener.open(FEED, timeout=5)
    content = r2.read().decode('utf-8', 'replace')
    print('FEED STATUS:', r2.getcode())
    snippet = content[:1000]
    print('FEED SNIPPET:\n', snippet)
    # save to file
    with open('feed_logged_in.html', 'w', encoding='utf-8') as fh:
        fh.write(content)
    print('Saved feed_logged_in.html')
except Exception as e:
    print('ERROR', e)
    sys.exit(1)
