"""Descriptive follow-up to D's prespecified paired grouping. No extra schedules."""
import csv
import statistics
from collections import defaultdict, Counter
from pathlib import Path
from itertools import product

D = Path("results/followup/D")
def table(name):
    with (D/name).open(newline='') as fp:
        return list(csv.DictReader(fp))
def save(name, rows):
    with (D/name).open("w",newline='') as fh:
        w=csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def main():
    by_input=defaultdict(dict)
    for row in table('contrasts.csv'):
        key=tuple(row[x] for x in ('family','width','seed','instance','supply','metric'))
        a=by_input[key]
        if row['layout'] in a or row['valid']!='1':
            raise ValueError('Unpaired input')
        a[row['layout']]=int(row['delta_steps'])
    effects=[]
    for key,v in sorted(by_input.items()):
        f,w,z,i,s,m=key
        a,b=v['compact'],v['spaced']
        effects.append(dict(family=f,width=w,seed=z,instance=i,supply=s,metric=m,compact=a,spaced=b,
            mean_steps=(a+b)/2,opposite=int(a*b<0),both_gain=int(min(a,b)>0),
            both_loss=int(max(a,b)<0),both_tie=int(a==b==0),one_tie=int((a==0)!=(b==0))))
    assert len(effects)==80*2*14
    save('circuit_effects.csv',effects)
    rows=[]
    for f,s,w,m in product(['qaoa','harvest_random'],['F1','F2'],['*','32','40'], sorted({a[5] for a in by_input})):
        x=[t for t in effects if t['family']==f and t['supply']==s and t['metric']==m and w in ('*',t['width'])]
        assert len(x)==(40 if w=='*' else 20)
        counts={k:sum(t[k]for t in x) for k in ('both_gain','both_tie','both_loss','one_tie','opposite')}
        assert sum(counts.values())==len(x)
        pos=sum(t['mean_steps']>0 for t in x)
        neg=sum(t['mean_steps']<0 for t in x)
        rows.append(dict(family=f,supply=s,width=w,metric=m,circuits=len(x),
            mean_steps=statistics.mean(t['mean_steps']for t in x),positive=pos,zero=len(x)-pos-neg,
            negative=neg,**counts))
    save('circuit_summary.csv',rows)
    print(len(effects),'paired circuit effects,',len(rows),'groups')
if __name__=='__main__':main()
