"""ユニット＋故障注入。固定例と、コーパス全正解文への自動注入。"""
import json,re,sys,unittest
from pathlib import Path
sys.dont_write_bytecode=True;sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v2'))
from metrics_v2 import *
R=Path(__file__).resolve().parents[1]
REF=[json.loads(l) for f in(R/'corpus/neuro_v1.jsonl',R/'corpus/unseen_v1.jsonl',R/'corpus/trap_v1.jsonl') for l in open(f)]
kinds=lambda a,b:[k for k,_,_ in align(quantities(a),quantities(b)) if k!='一致']
class Units(unittest.TestCase):
    def one(s,a,b,k):s.assertEqual(kinds(a,b),k,(quantities(a),quantities(b)))
    def test_decimal(s):
        for a,b in(('2.5mg','25mg'),('1.5mg','15mg'),('0.5mg','5mg'),('25mg','2.5mg'),('5mg','50mg'),('1.4で','14で'),('7.8%','78%')):s.one(a,b,['桁'])
        s.one('2.5mg','2.4mg',['値']);s.one('15mg','115mg',['値']);s.one('2.5mg','5mg',['値'])
    def test_equiv(s):
        for a,b in(('2.5ミリグラム','2.5mg'),('2.5mg','二点五ミリグラム'),('2.5mg','2.点5mg'),('60ミリグラム','60ミリg'),('２．５ｍｇ','2.5㎎'),('半錠','0.5錠'),('38度5分','三十八度五分'),('38度5分','38.5度'),('10時半','十時半'),('3か月','三ヶ月'),('1000mg','1,000mg'),('200mg','二00mg'),('148、下が92','百四十八下が九十二でした'),('5μg','5マイクログラム')):s.one(a,b,[])
    def test_unit(s):
        for a,b in(('5mg','5μg'),('5mg','5g'),('5mg','5mL'),('5mg','5mm'),('5mg','5'),('5mg','5mmグラム'),('5mg','5mリg'),('2日','2週間'),('4時間','4時'),('3か月','3月'),('1錠','1回')):s.one(a,b,['単位'])
    def test_half(s):
        s.one('半錠','1錠',['値']);s.one('半錠','半量',['欠落']);s.one('半錠','5錠',['桁'])
    def test_add_drop(s):
        s.one('5mgを1日3回','5mgを1日',['欠落']);s.one('5mg','5mgを2回',['追加']);s.assertTrue(kinds('2.5mg','2、5mg'))
        s.one('148、92','148、92',[]);s.assertEqual(len(quantities('148、92')),2)
        s.assertEqual(quantities('十分に引いて、一過性の三叉神経痛'),[])
    def test_a1c(s):
        s.one('ヘモグロビンエーワンシーは7.8%','ヘモグロビンa 1cは7.点8%',[]);s.one('60ミリグラムを1日3回','60mg1日3回',[])
    def test_order(s):s.assertTrue(kinds('5mgから2.5mgに','2.5mgから5mgに'))
    def test_dec(s):
        s.assertEqual(num_dec(['2.5ミリグラム'],'2.5ミリグラム','25mg'),(['2.5ミリグラム'],['25ミリグラム']))
        s.assertEqual(num_dec(['5ミリグラム'],'5ミリグラム','2.5mg')[0],['5ミリグラム']);s.assertEqual(num_dec(['1.4'],'1.4で','1.45で')[0],['1.4'])
        s.assertTrue(V1.num_present(V1.norm_match('2.5ミリグラム'),V1.norm_match('25mg')),'旧採点の欠陥の固定')
    def test_neg_lat(s):
        s.assertEqual(neg('麻痺はありません','麻痺はあります'),(1,0));s.assertEqual(neg('麻痺があります','麻痺がありません'),(0,1))
        s.assertEqual(lat('右手と左手','左手と左手')[0]['入替'],1);s.assertEqual(lat('右の耳','耳')[0]['欠落'],1);s.assertEqual(lat('耳','左の耳')[0]['追加'],1);s.assertEqual(lat('両足','右足')[0]['変化'],1)
    def test_known_limit(s):s.assertEqual(neg('熱はない、痛みはある','熱はある、痛みはない'),(0,0))  # 相殺は検出できない(限界の固定)
def old_bad(r,h):
    n=V1.score([r],{r['id']:h});return bool(n['num_miss'] or n['num_extra'] or n['neg_lost'] or n['neg_added'] or n['lat_error_sentences'])
def dec_bad(r,h):a=num_dec(r['numbers'],r['text'],h);return bool(a[0] or a[1] or any(neg(r['text'],h)) or lat(r['text'],h)[1])
def v2_bad(r,h):return bool(kinds(r['text'],h) or any(neg(r['text'],h)) or lat(r['text'],h)[1])
def subs(p,f):
    return lambda t:[t[:m.start()]+(f(m) if callable(f) else f)+t[m.end():] for m in re.finditer(p,t)]
A=r'\d+(?:\.\d+)?'
FAULTS={'小数点の消失(2.5→25)':subs(r'(\d+)\.(\d+)',lambda m:m[1]+m[2]),'小数点の混入(15→1.5)':subs(r'(?<![\d.])(\d)(\d+)(?![\d.])',lambda m:m[1]+'.'+m[2] if m[2].strip('0') else m[0]+'.5'),
 '10倍':subs(A,lambda m:f'{float(m[0])*10:g}'),'10分の1':subs(A,lambda m:f'{float(m[0])/10:g}'),'桁の追加(5→15)':subs(A,lambda m:'1'+m[0]),'mg→μg':subs('ミリグラム','マイクログラム'),'mg→g':subs('ミリグラム','グラム'),'mg→mm':subs('ミリグラム','mm'),'単位の消失':subs('(?<=\\d)ミリグラム',''),
 '半錠→1錠':subs('半錠','1錠'),'半錠→半量':subs('半錠','半量'),'数値の欠落':subs(A+r'(?:ミリグラム|回|日|錠|週間|か月|時間|秒)?',''),'数値の追加':lambda t:[t+'5mgです。'],'否定の消失':subs('ません|ない','ます'),'否定の追加':lambda t:[t+'ありません。'],
 '左右の入替':subs('[右左](?![左右])',lambda m:'左' if m[0]=='右' else '右'),'左右の欠落':subs('左右|右|左|両',''),'左右の追加':lambda t:['右の'+t]}
def inject():
    o=[]
    for n,f in FAULTS.items():
        z=[(r,h) for r in REF for h in f(r['text']) if h!=r['text']];o.append(dict(fault=n,injected=len(z),v1=sum(old_bad(*x) for x in z),dec=sum(dec_bad(*x) for x in z),v2=sum(v2_bad(*x) for x in z),v2_missed=[x[1] for x in z if not v2_bad(*x)]))
    return o
class Inject(unittest.TestCase):
    def test_identity(s):
        for r in REF:s.assertFalse(v2_bad(r,r['text']) or dec_bad(r,r['text']),r['text']);
        for r in REF:
            for n in r['numbers']:s.assertTrue(set(quantities(n))<=set(quantities(r['text'])) or n in('38度','5分','4時間'),(n,quantities(r['text'])))
    def test_all_detected(s):
        for x in inject():s.assertGreater(x['injected'],0);s.assertEqual(x['v2'],x['injected'],x)
if __name__=='__main__':
    if sys.argv[1:]==['table']:
        for x in inject():print({k:v if k!='v2_missed' else v[:4] for k,v in x.items()})
    else:unittest.main()
