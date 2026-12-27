"""Recompute and compare the historical v2 groups using the public CLI."""
import csv, subprocess, sys, tempfile
from pathlib import Path
R=Path(__file__).resolve().parents[1]
keys=('clips','cer_decimal','cer_strict_v1','dec_edits','dec_ref_chars','q_ref','q_ok','q_scale','q_value','q_unit','q_drop','q_add','drug_error','neg_lost','neg_added','lat_swap','lat_drop','lat_add','lat_change','critical_q')
def load(path):
    with path.open() as f:
        return {(r['engine'],r['set']):r for r in csv.DictReader(f)}
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'result.csv'
    subprocess.run([sys.executable,str(R/'score.py'),str(R/'results/historical-hypotheses.jsonl'),'--out',str(p)],check=True)
    old,new=load(R/'results/scores-v2.csv'),load(p)
    assert len(old)==71 and old.keys()<=new.keys()
    for k in old:
        for col in keys:
            assert abs(float(old[k][col])-float(new[k][col]))<1e-8,(k,col)
    print(f'PASS: {len(old)} groups × {len(keys)} metrics ({len(old)*len(keys)} comparisons)')
