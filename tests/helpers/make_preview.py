import base64, os, sys, re
import argparse, tempfile
ap = argparse.ArgumentParser(description='把构建产物 cangqiong.html 注入运行时资源，生成离线可打开的预览页（仅测试用）')
ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ap.add_argument('--out-dir', default=None, help='输出目录（默认：系统临时目录下新建 cq-web-test-*）')
args = ap.parse_args()
REPO = os.path.abspath(args.root)
WEB = os.path.join(REPO, 'apps', 'cangqiong', 'web')
WORK = args.out_dir or tempfile.mkdtemp(prefix='cq-web-test-')
os.makedirs(WORK, exist_ok=True)
OUT = os.path.join(WORK, 'preview.html')
RAW_OUT = os.path.join(WORK, 'preview_raw.html')
def du(p, mime='image/jpeg'):
    return 'data:%s;base64,%s' % (mime, base64.b64encode(open(p, 'rb').read()).decode())
def inject(raw, token):
    html = raw.replace('__TOKEN__', token)
    html = html.replace('__TITLE__', '苍穹小站·绘忆')
    bg = du(os.path.join(WEB, 'bg.jpg'))
    html = html.replace('__BG__', bg).replace('__MIKU__', bg)
    html = html.replace('__CONTACT_AVATAR__', du(os.path.join(WEB, 'contact_avatar.png'), 'image/png'))
    for i in range(1, 7):
        html = html.replace('__L%d__' % i, du(os.path.join(WEB, 'layers', 'l%d.png' % i), 'image/png'))
    html = html.replace('__L5__', du(os.path.join(WEB, 'layers', 'l5.png'), 'image/png'))
    return html
raw = open(os.path.join(WEB, 'cangqiong.html'), encoding='utf-8').read()
html = inject(raw, 'preview-token')
if not os.path.isfile(os.path.join(WEB, 'cangqiong.html')):
    raise SystemExit('缺少构建产物 apps/cangqiong/web/cangqiong.html，请先运行 python tools/release/build_web.py')
open(OUT, 'w', encoding='utf-8').write(html)
left = sorted(set(x for x in re.findall(r'__[A-Za-z0-9_:]+__', html) if x not in ('__CQ_BOOT__',)))
print('preview written', len(html), '| leftover placeholders:', left)
raw_html = inject(raw, '__TOKEN__')
open(RAW_OUT, 'w', encoding='utf-8').write(raw_html)
print('preview_raw written', len(raw_html))
