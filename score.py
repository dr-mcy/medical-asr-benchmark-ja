#!/usr/bin/env python3
"""Score UTF-8 JSONL [{engine,set,id,hyp}] against public text references."""
import argparse,csv,json,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'v2'))
import metrics_v2 as m

def lines(path):
    with Path(path).open(encoding='utf-8') as f:
        return [json.loads(l) for l in f if l.strip()]

def summarize(rows, refs):
    by=defaultdict(list)
    seen=set()
    for r in rows:
        key=(r['engine'],r['set'],r['id'])
        if key in seen: raise ValueError(f'duplicate benchmark key: {key}')
        seen.add(key)
        if r['id'] not in refs: raise ValueError(f'unknown reference: {r["id"]}')
        if not isinstance(r['hyp'],str): raise TypeError('hyp must be a string')
        by[key[:2]].append(r)
        if key[1] in ('U1','U2'): by[(key[0],'U')].append(r)
        if key[1] in ('T1','T2'): by[(key[0],'T')].append(r)
    for (engine,group), rr in sorted(by.items()):
        c=Counter()
        for r in rr:
            g=refs[r['id']]; t=g['text']; h=r['hyp']
            # Original historic strict CER removes punctuation, including decimal points.
            v=m.V1.score([g],{g['id']:h})
            c.update(edits=v['edits'],ref_chars=v['ref_chars'],
                     raw_edits=m.V1.edit_distance(t,h),raw_ref_chars=len(t),
                     dec_edits=m.V1.edit_distance(m.keep_dec(t),m.keep_dec(h)),dec_ref_chars=len(m.keep_dec(t)))
            q=Counter(k for k,_,_ in m.align(m.quantities(t),m.quantities(h)))
            nl,na=m.neg(t,h); lat,lb=m.lat(t,h)
            drugs=len(v['sentences'][g['id']]['missed_drugs'])
            c.update(q_ref=len(m.quantities(t)),q_ok=q['一致'],q_scale=q['桁'],q_value=q['値'],q_unit=q['単位'],q_drop=q['欠落'],q_add=q['追加'],
                     drug_error=drugs,neg_lost=nl,neg_added=na,lat_swap=lat['入替'],lat_drop=lat['欠落'],lat_add=lat['追加'],lat_change=lat['変化'],
                     critical_q=int(bool(drugs or any(k!='一致' for k in q) or nl or na or lb)))
        yield dict(engine=engine,set=group,clips=len(rr),**c,cer_decimal=round(c['dec_edits']/c['dec_ref_chars'],4),
                   cer_strict_v1=round(c['edits']/c['ref_chars'],4),cer_literal=round(c['raw_edits']/c['raw_ref_chars'],4))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('hypotheses',type=Path)
    p.add_argument('--out',type=Path,default=None)
    a=p.parse_args()
    refs={r['id']:r for name in ('neuro_v1','unseen_v1','trap_v1') for r in lines(ROOT/'corpus'/f'{name}.jsonl')}
    rows=list(summarize(lines(a.hypotheses),refs))
    if not rows: p.error('no hypotheses')
    if a.out:
        with a.out.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    else: print(json.dumps(rows,ensure_ascii=False,indent=2))
