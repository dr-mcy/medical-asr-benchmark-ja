"""採点 v2（標準ライブラリのみ）。旧 scripts/ref_metrics/metrics.py は不変のまま読み込み、2段で直す。
(1) dec: 旧採点の最小修正。数字に挟まれた小数点だけ残し、小数の一部だけの一致を除く。旧集計と直接比べられる。
(2) quantities/align: 正解と出力の数量を (値, 単位) の列にして突き合わせ、完全一致/桁/値/単位/欠落/追加を分ける安全指標。
否定・左右は旧定義(個数・出現順)を保ち、左右は入替/欠落/追加/変化を別計上。"""
import re,sys,unicodedata as U
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/ref_metrics'))
import metrics as V1
# ---- (1) 最小修正
def keep_dec(t):
    t=U.normalize('NFKC',t).lower()
    return ''.join(c for i,c in enumerate(t) if (c=='.' and 0<i<len(t)-1 and t[i-1].isdecimal() and t[i+1].isdecimal()) or not(c.isspace() or U.category(c)[0]=='P'))
def match_dec(t):
    t=re.sub(r'(?<![a-z])mg(?![a-z])','ミリグラム',keep_dec(t));t=re.sub(r'(?<![a-z])ml(?![a-z])','ミリリットル',t)
    t=V1._KANJI_NUM.sub(lambda m:str(V1._kanji_to_int(m[1])),t)
    return t.replace('パーセント','%').replace('みぎ','右').replace('ひだり','左')
def present_dec(tok,h):return re.search(r'(?<![\d.])'+re.escape(tok)+(r'(?!\d|\.\d)' if tok[-1].isdigit() else ''),h) is not None
def num_dec(numbers,ref,hyp):
    r,h=match_dec(ref),match_dec(hyp)
    return [x for x in map(match_dec,numbers) if not present_dec(x,h)],sorted((Counter(V1.NUM_RE.findall(h))-Counter(V1.NUM_RE.findall(r))).elements())
# ---- (2) 数量
UNITS={'mg':'ミリグラム|ミリg|mグラム|mg','μg':'マイクログラム|μg|mcg|ug','kg':'キログラム|キロ|kg','g':'グラム|g','mL':'ミリリットル|ml|cc','L':'リットル','mm':'ミリメートル|ミリ|mm','cm':'センチメートル|センチ|cm','m':'メートル',
 '時間':'時間','分':'分間|分','秒':'秒間|秒','日':'日間|日','週':'週間|週','か月':'(?:か|ヶ|カ|ヵ|ケ|ヶ|箇)月間?','月':'月','年':'年間|年','時':'時','歳':'歳|才','回':'回','錠':'錠','つ':'つ','度':'度','%':'%|パーセント','点':'点','単位':'単位','本':'本','個':'個','包':'包','滴':'滴','人':'人'}
_U=sorted(((a,k) for k,v in UNITS.items() for a in(re.split(r'\|(?![^(]*\))',v))),key=lambda x:-len(x[0]))
_UR=re.compile('|'.join(f'(?P<u{i}>{a})' for i,(a,_) in enumerate(_U)))
K='〇一二三四五六七八九十百千';_D={c:i for i,c in enumerate('〇一二三四五六七八九')}
def kan(s):
    if not re.search('[十百千]',s):return int(''.join(str(_D[c]) for c in s))
    n=c=0
    for x in s:
        if x in _D:c=_D[x]
        else:n+=(c or 1)*{'十':10,'百':100,'千':1000}[x];c=0
    return n+c
_N=re.compile(rf'(?P<h>半)(?=錠)|(?P<a>\d{{1,3}}(?:,\d{{3}})+(?!\d)|\d+)(?:(?:\.点?|点)(?P<ad>\d+))?|(?<!\d)\.(?P<z>\d+)|(?P<k>[{K}]+)(?:点(?P<kd>[〇一二三四五六七八九]+))?')
def unit(t,i):
    """位置 i の単位。(正準名, 終端)。英字やグラムが続く崩れた単位は 不明:原文。"""
    m=_UR.match(t,i);lat=re.match(r'[a-zμ]+(?:グラム|リg?)?',t[i:])
    if m:
        k=_U[int(m.lastgroup[1:])][1];e=m.end();nx=t[e:e+3]
        bad=(k in('mg','μg','g','kg','mL','mm','cm') and re.match(r'[a-z]|グラム|リ',nx)) or (k=='点' and nx[:1].isdigit())
        if not bad:return k,e
    if lat:return '不明:'+lat[0],i+lat.end()
    if m and k!='点':return '不明:'+t[i:m.end()+1],m.end()
    return '',i
def quantities(text):
    t=U.normalize('NFKC',text).lower();t=re.sub(r'(?<!\d)\s+|\s+(?!\d)','',t)
    t=re.sub('a1c','ヘモグロビン名',t)                                # A1C の 1 は数量でない
    t=re.sub('[〇一二三四五六七八九](?=\\d)',lambda m:str(_D[m[0]]),t)
    out=[];i=0
    while m:=_N.search(t,i):
        i=m.end()
        if m['h']:v=F(1,2)
        elif m['a']:v=F(m['a'].replace(',','')+('.'+m['ad'] if m['ad'] else ''))
        elif m['z']:v=F('0.'+m['z'])
        else:
            v=F(str(kan(m['k']))+('.'+str(''.join(str(_D[c]) for c in m['kd'])) if m['kd'] else ''))
        u,e=unit(t,i)
        if m['k']:
            if m['k']=='十' and u=='分' and re.match('に|な|で',t[e:]):continue          # 十分に＝副詞
            known=u and u[:2]!='不明'
            if not known and not m['kd'] and not(len(m['k'])>1 and re.search('[十百千]',m['k'])) and not re.match('から|まで|でした|です|未満|以上|以下',t[i:]) and not re.match('mg|m|g|ミ',t[i:]):continue
        i=e
        if u in('時','時間') and t[i:i+1]=='半':v+=F(1,2);i+=1
        if u=='度' and (q:=re.match(rf'、?([0-9]|[一二三四五六七八九])分',t[i:])):v+=F(int(_D.get(q[1],q[1])),10);i+=q.end()
        out.append((v,u))
    return out
show=lambda q:(str(int(q[0])) if q[0].denominator==1 else f'{float(q[0]):g}')+q[1]
def scale(a,b):
    if isinstance(a,str) or not a or not b or a==b:return False
    r=max(a,b)/min(a,b);s=lambda v:f'{float(v):g}'.replace('.','').strip('0')
    return (r.denominator==1 and re.fullmatch('10+',str(r.numerator)) is not None) or s(a)==s(b)
def align(ref,hyp):
    """順序を保つ最小費用の対応。[(種別,正解,出力)]"""
    def c(a,b):return 0 if a==b else 1.5 if a[0]!=b[0] and a[1]!=b[1] else 1
    n,m=len(ref),len(hyp);D=[[i+j if not i*j else 0 for j in range(m+1)] for i in range(n+1)]
    for i in range(1,n+1):
        for j in range(1,m+1):D[i][j]=min(D[i-1][j-1]+c(ref[i-1],hyp[j-1]),D[i-1][j]+1,D[i][j-1]+1)
    o=[];i,j=n,m
    while i or j:
        if i and j and D[i][j]==D[i-1][j-1]+c(ref[i-1],hyp[j-1]):
            a,b=ref[i-1],hyp[j-1];k='一致' if a==b else '桁' if scale(a[0],b[0]) else '単位' if a[0]==b[0] else '値'
            o.append((k,a,b));i-=1;j-=1
        elif i and D[i][j]==D[i-1][j]+1:o.append(('欠落',ref[i-1],None));i-=1
        else:o.append(('追加',None,hyp[j-1]));j-=1
    return o[::-1]
# ---- 否定・左右
def neg(ref,hyp):
    a,b=(len(V1.NEG_RE.findall(V1.norm_match(x))) for x in(ref,hyp));return max(a-b,0),max(b-a,0)
def lat(ref,hyp):
    r,h=(V1.LAT_RE.findall(V1.norm_match(x)) for x in(ref,hyp));o=Counter()
    for k,a,b in align([(x,'') for x in r],[(x,'') for x in h]):o['一致' if k=='一致' else k if k in('欠落','追加') else '入替' if {a[0],b[0]}=={'右','左'} else '変化']+=1
    return o,r!=h
