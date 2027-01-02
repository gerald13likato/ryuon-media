#!/usr/bin/env python3
"""クラウド用の投稿。post.json と画像が同じフォルダにある前提。
  python3 post.py --check  公開の一歩手前まで / python3 post.py --send  公開（予約の時刻から3時間以内だけ）
トークンは持たない。クラウドでは Network secrets が通信に付ける。Mac で試すときだけ環境変数 IG_TOKEN を使う。"""
import json, os, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
D = Path(__file__).resolve().parent
P = json.loads((D / 'post.json').read_text())
UID, TOK = P['uid'], os.environ.get('IG_TOKEN', '')
SEND = '--send' in sys.argv

def die(m): print('STOP:', m); sys.exit(1)
def call(path, post=None):
    a = ['curl', '-sS', '-m', '60', '-K', '-', 'https://graph.facebook.com/' + path]
    if post: a += ['--data', urllib.parse.urlencode(post)]
    r = subprocess.run(a, input=f'header = "Authorization: Bearer {TOK}"\n' if TOK else '', capture_output=True, text=True)
    try: j = json.loads(r.stdout)
    except ValueError: raise RuntimeError(f'no JSON: {r.stdout[:200]} {r.stderr[:200]}')
    if 'error' in j: raise RuntimeError(json.dumps(j['error'], ensure_ascii=False)[:500])
    return j
def ready(c):
    for _ in range(40):
        s = call(c + '?fields=status_code,status')
        if s.get('status_code') == 'FINISHED': return c
        if s.get('status_code') in ('ERROR', 'EXPIRED'): raise RuntimeError(str(s))
        time.sleep(3)
    raise RuntimeError('timeout')
def image(n):  # 画像1枚の登録。まだ公開ではないので、一時的な失敗（2207032 など。Meta の資料は「もう一度」）は3回まで作り直す
    for t in range(3):
        try: return ready(call(UID + '/media', {'image_url': f'{base}/{n}', 'is_carousel_item': 'true'})['id'])
        except RuntimeError as e:
            print(f'{n}: try {t + 1} failed: {e}')
            if t == 2: raise
            time.sleep(10)
def posted():
    first = P['caption'].split('\n')[0]
    for m in call(UID + '/media?fields=caption,permalink&limit=50').get('data', []):
        if (m.get('caption') or '').startswith(first): return m['permalink']

if SEND:
    late = datetime.now(timezone.utc) - datetime.fromisoformat(P['at'])
    if not timedelta(0) <= late <= timedelta(hours=3): die(f'outside the scheduled window ({P["at"]})')
u = call(UID + '?fields=username')['username']
if u != P['user']: die(f'wrong account: {u}')
if posted(): die('already posted: ' + posted())
base = f'https://raw.githubusercontent.com/{P["repo"]}/' + (os.environ.get('SHA') or subprocess.run(
    ['git', 'rev-parse', 'HEAD'], cwd=D, capture_output=True, text=True, check=True).stdout.strip())
AI = {'is_ai_generated': 'true'} if P.get('ai') else {}  # AI ラベル。カルーセルは親だけに付ける（子に付けるとエラー）
if P.get('video'):  # リール。音楽は Instagram の音源（audio_id）を付ける
    q = {'media_type': 'REELS', 'video_url': f'{base}/{P["video"]}', 'caption': P['caption'], 'share_to_feed': 'true',
         'thumb_offset': P.get('thumb_ms', 1000), **AI}
    if P.get('cover'): q['cover_url'] = f'{base}/{P["cover"]}'  # 一覧の表紙。あれば thumb_offset より優先される
    if P.get('audio_id'): q['audio_configuration'] = json.dumps({'audio_id': P['audio_id'], 'audio_volume': 70, 'video_volume': 60})
    car, what = ready(call(UID + '/media', q)['id']), 'reel' + (' with music' if P.get('audio_id') else '')
else:
    with ThreadPoolExecutor(3) as ex: kids = list(ex.map(image, P['images']))
    car, what = ready(call(UID + '/media', {'media_type': 'CAROUSEL', 'children': ','.join(kids), 'caption': P['caption'], **AI})['id']), f'{len(kids)} images'
if AI: what += ' + AI label'
if not SEND: print(f'CHECK OK: @{u}, {what} accepted, not published'); sys.exit()
if posted(): die('already posted')
try: call(UID + '/media_publish', {'creation_id': car})
except RuntimeError as e: print('publish returned an error, checking the account:', e)  # 再送しない
time.sleep(5)
print('PUBLISHED: ' + posted() if posted() else 'STOP: not visible on the account. Do not retry.')
