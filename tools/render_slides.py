#!/usr/bin/env python3
"""Chụp sẵn ảnh từng trang proposal để nút "Tải PDF" chạy nhanh và luôn đủ hình.

Trang không có thông tin cá nhân hoá ([data-field], [data-qr], [data-show-if]) được chụp thành
public/proposal/<id>/render/<slide-id>.jpg; thẻ <section> của trang đó (trong index.html và client.html)
được gắn data-render="render/<slide-id>.jpg?v=<mã nội dung>". Khi xuất PDF, viewer.js ghép thẳng các ảnh này;
chỉ các trang có thông tin khách (bìa, trang cuối…) mới được vẽ lại trên trình duyệt.

Chạy lại script mỗi khi sửa nội dung một proposal (mã nội dung đổi thì ảnh cũ không được dùng nữa):
    pip install playwright && python -m playwright install chromium
    python3 tools/render_slides.py                 # mọi proposal dạng trình chiếu
    python3 tools/render_slides.py redsun-bos      # một proposal
Tuỳ chọn: CHROME=/đường/dẫn/chrome để dùng Chrome có sẵn.
"""
import hashlib, http.server, os, re, sys, threading, functools
from playwright.sync_api import sync_playwright

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public')
PROP = os.path.join(ROOT, 'proposal')
DYNAMIC = re.compile(r'data-field=|data-qr=|data-show-if=')
SECTION = re.compile(r'<section\b[^>]*\bclass="[^"]*\bslide\b[^"]*"[^>]*>.*?</section>', re.S)
VIEWER_V = 3

def slides_of(html):
    out = []
    for m in SECTION.finditer(html):
        s = m.group(0)
        sid = re.search(r'\bid="([^"]+)"', s.split('>', 1)[0]).group(1)
        body = re.sub(r'\sdata-render="[^"]*"', '', s)
        body = re.sub(r'<aside>.*?</aside>', '', body, flags=re.S)     # ghi chú không ảnh hưởng ảnh
        out.append((sid, body))
    return out

def tag(html, renders):
    html = re.sub(r'\sdata-render="[^"]*"', '', html)
    def add(m):
        head = m.group(0)
        sid = re.search(r'\bid="([^"]+)"', head).group(1)
        return head[:-1] + f' data-render="{renders[sid]}">' if sid in renders else head
    html = re.sub(r'<section\b[^>]*\bclass="[^"]*\bslide\b[^"]*"[^>]*>', add, html)
    return re.sub(r'(_shared/viewer\.js)(\?v=\d+)?', rf'\1?v={VIEWER_V}', html)

def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Quiet, directory=ROOT)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def render(page, base, pid):
    client = os.path.join(PROP, pid, 'client.html')
    html = open(client, encoding='utf-8').read()
    slides = slides_of(html)
    outdir = os.path.join(PROP, pid, 'render')
    os.makedirs(outdir, exist_ok=True)
    page.goto(f'{base}/proposal/{pid}/client.html?embed=1', wait_until='networkidle')
    page.add_style_tag(content='.slide,.slide *{animation:none!important;transition:none!important}#bar,#notes{display:none!important}')
    page.evaluate('document.fonts.ready')
    renders, keep = {}, set()
    for i, (sid, body) in enumerate(slides):
        if DYNAMIC.search(body):
            continue
        page.evaluate(f'RS.show({i})')
        page.evaluate("""async () => { const s = document.querySelector('.slide.active');
            await Promise.all([...s.querySelectorAll('img')].map(im => im.complete ? 0 : new Promise(r => { im.onload = im.onerror = r; })));
            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }""")
        name = f'{sid}.jpg'
        page.locator('.slide.active').screenshot(path=os.path.join(outdir, name), type='jpeg', quality=86, animations='disabled')
        renders[sid] = f'render/{name}?v=' + hashlib.sha1(body.encode()).hexdigest()[:10]
        keep.add(name)
    for f in os.listdir(outdir):                     # bỏ ảnh của trang đã xoá
        if f not in keep: os.remove(os.path.join(outdir, f))
    for fn in ('index.html', 'client.html'):
        p = os.path.join(PROP, pid, fn)
        s = open(p, encoding='utf-8').read()
        open(p, 'w', encoding='utf-8').write(tag(s, renders))
    print(f'{pid}: {len(renders)}/{len(slides)} trang chụp sẵn, {len(slides) - len(renders)} trang vẽ khi xuất (có thông tin khách)')

def main():
    ids = sys.argv[1:] or sorted(d for d in os.listdir(PROP)
                                 if os.path.isfile(os.path.join(PROP, d, 'client.html')))
    srv = serve()
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    with sync_playwright() as p:
        kw = {'executable_path': os.environ['CHROME']} if os.environ.get('CHROME') else {}
        b = p.chromium.launch(**kw)
        page = b.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
        for pid in ids:
            render(page, base, pid)
        b.close()
    srv.shutdown()

if __name__ == '__main__':
    main()
