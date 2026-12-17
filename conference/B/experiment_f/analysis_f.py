"""F v2 primary and secondary analysis. Frozen before the first held-out schedule."""
from common_f import *
import argparse
from statistics import mean, median
import numpy as np
STRATA=(('qaoa',32),('qaoa',40),('harvest_random',32),('harvest_random',40))
METRICS={'G_1':('KCL',ONCE),'G_plus':(ONCE,REPEAT),'G_R':('KCL',REPEAT)}
for p in ('CKL','CL','CK'):
    METRICS['repeat_vs_'+p]=(p,REPEAT)
    METRICS['once_vs_'+p]=(p,ONCE)
def metrics(x):return [k for k,(l,r)in METRICS.items()if l in x and x[l]!='' and r in x and x[r]!='']
def concat(name,stages):
    return [v for d in stages for v in rows(F/d/(name+'.csv'))]
def tagged(d):
    if not d['state']:return 'none'
    return 'strict' if int(d['gap_at_first'])<0 else 'tie'
def sign(x):return int(x>0)-int(x<0)
def indexed(stages):
    data=rows(F/'reference_links.csv')+concat('runs',stages)
    cells=defaultdict(dict)
    ids=set()
    for r in data:
        k,p=r['pair_id'],r['policy']
        check(r['status']=='complete' and p not in cells[k] and r['run_id'] not in ids,'invalid record')
        ids.add(r['run_id']);cells[k][p]=r
    pilot={r['run_id']for r in rows(F/'pilot/runs.csv')}
    check(not ids&pilot and len(ids)==(7392 if len(stages)==1 else 9312),'ID coverage')
    fields=list(dict.fromkeys(k for r in data for k in r))
    for records in cells.values():
        ref=records['KCL']
        check(set(records)==set(policies(ref)),'policy coverage')
        for r in records.values():
            check(all(r[k]==ref[k] for k in INFO+['dag_sha256','layout_sha256','input_sha256','operations']),'paired identity')
            check(sha(r['raw_file'])==r['raw_sha256'],'raw hash')
    return data,cells,fields
def summarize(group,metric):
    a,b=METRICS[metric]
    gains=[r[metric]for r in group]
    return dict(contrast=metric,baseline=a,variant=b,conditions=len(group),
       circuits=len(set(r['instance']for r in group)) if group[0]['block'] in ('D','NEW') else '',
       templates=len(set(r['template']for r in group)) if group[0]['template'] else '',
       mean_base=mean(r[a]for r in group),mean_variant=mean(r[b]for r in group),
       mean_gain=mean(gains),median_gain=median(gains),min_gain=min(gains),max_gain=max(gains),sum_gain=sum(gains),
       mean_relative_pct=mean(100*r[metric]/r[a]for r in group),
       wins=sum(x>0 for x in gains),ties=gains.count(0),losses=sum(x<0 for x in gains),
       triggered=sum(r['first_type']!='none'for r in group),repeat_total=sum(r['repeat_count']for r in group),
       repeated=sum(r['repeat_count']>1 for r in group),opposite=sum(r['opposite']for r in group))
def groups(grid,match):
    parts=defaultdict(list)
    for r in grid:
        axes=[('all','all'),('layout',r['layout']),('first_type',r['first_type']),
              ('repeat_use',str(min(2,r['repeat_count']))+'+' if r['repeat_count']>=2 else str(r['repeat_count']))]
        if r['state']:axes.append(('triggered','yes'))
        if r['block']=='E3':
            axes.extend([('gap',r['gap']),('r',r['repeat']),('gap_r',r['gap']+'/'+r['repeat']),('template',r['template'])])
        elif r['block']=='E3t':
            axes.extend([('tier',r['tier']),('tier_mode',r['tier']+'_'+r['mode']),('length_A',r['a'])])
            if r['pair_id'] in match:
                axes.extend([('matched','yes'),('matched_mode',r['mode']),('matched_mode_a',r['mode']+'/'+r['a'])])
        family_width=[('*','*')]
        if r['block'] in ('NEW','D'):
            family_width.extend([(r['family'],'*'),(r['family'],r['width']),('*',r['width'])])
        for y,w in family_width:
            for a,v in axes:parts[r['block'],r['supply'],y,w,a,v].append(r)
    out=[]
    for key,g in sorted(parts.items()):
        block,supply,family,width,axis,value=key
        for met in metrics(g[0]):
            out.append(dict(block=block,supply=supply,family=family,width=width,axis=axis,value=value,**summarize(g,met)))
    return out
def effect_records(grid):
    by=defaultdict(dict)
    for r in grid:
        if r['block'] in ('D','NEW'):
            item=by[r['block'],r['supply'],r['family'],int(r['width']),int(r['seed'])]
            check(r['layout'] not in item,'duplicate layout')
            item[r['layout']]=r
    out=[]
    for (block,sup,family,w,seed),dual in sorted(by.items()):
        x,y=dual['compact'],dual['spaced']
        for metric in METRICS:
            a,b=x[metric],y[metric]
            agreement=('opposite' if a*b<0 else 'both_tie' if a==b==0 else 'one_tie' if not a*b
                       else 'both_win' if a>0 else 'both_loss')
            out.append(dict(block=block,supply=sup,family=family,width=w,seed=seed,instance=x['instance'],
                 contrast=metric,compact=a,spaced=b,mean_gain=(a+b)/2,agreement=agreement))
    return out
def primary(grid,eff):
    target=[r for r in grid if r['block']=='NEW' and r['supply']=='F1']
    check(len(target)==160 and len({r['instance'] for r in target})==80,'primary denominator')
    vals={}; samp=np.random.default_rng(151215).integers(0,20,size=(10000,4,20))
    dist=[]; enroll=[]
    for f,w in STRATA:
        strata=sorted((r for r in eff if (r['family'],r['width'])==(f,w) and r['block']=='NEW' and r['supply']=='F1' and r['contrast']=='G_R'),key=lambda x:x['seed'])
        check(len(strata)==20,'stratum')
        dist.append([r['mean_gain']for r in strata]);enroll.append([r['seed']for r in strata])
    data=np.array(dist)
    sampled=data[np.arange(4)[None,:,None],samp].mean(axis=(1,2))
    ci=np.quantile(sampled,[.025,.975],method='linear').tolist()
    check(data.mean()==mean(r['G_R']for r in target),'balanced estimator')
    for fam in ('all','qaoa','harvest_random'):
        g=[r for r in target if fam=='all' or r['family']==fam]
        v={m:summarize(g,m) for m in METRICS}
        v['mean_times']={p:mean(r[p]for r in g) for p in FULL}
        v['repeat_beats_four']=all(v['mean_times'][p]>v['mean_times'][REPEAT]for p in ('KCL','CKL','CL','CK'))
        v['once_beats_four']=all(v['mean_times'][p]>v['mean_times'][ONCE]for p in ('KCL','CKL','CL','CK'))
        v['additional']=v['G_plus']['mean_gain']>0
        vals[fam]=v
    both=[vals[f]for f in ('qaoa','harvest_random')]
    return dict(cohort='NEW F1',families=vals,primary_mean=float(data.mean()),ci95=ci,bootstrap_seed=151215,
        bootstrap_samples=10000,method='stratified paired circuit bootstrap; linear percentile',
        strata=STRATA,ascending_seeds=enroll,draws_sha256=hashlib.sha256(samp.tobytes()).hexdigest(),
        positive_interval=ci[0]>0,repeat_candidate=all(v['repeat_beats_four'] for v in both),
        once_candidate=all(v['once_beats_four']for v in both),
        recommend_repeat=all(v['repeat_beats_four'] and v['additional']for v in both))
def build(prior=False):
    stages=['prior'] if prior else ['prior','new']
    out=F/'prior_summary' if prior else F;out.mkdir(exist_ok=True)
    for d in stages:
        proof=read(F/d/'validation.json')
        check(proof['passed'] and proof['index_sha256']==sha(F/d/'runs.csv'),'validation '+d)
    data,cells,fields=indexed(stages)
    div=concat('divergence',stages)
    check(len(cells)==len(div)==len({r['pair_id'] for r in div})==(1688 if prior else 2008),'pair count')
    matched=rows(BASE/'E/e3_tail/matched.csv')
    match={t[n]for t in matched for n in ('parallel_id','serial_id')}
    check(len(match)==30,'matched')
    grid=[]; contrasted=[]
    for d in div:
        i=d['pair_id'];z=cells[i]
        r={**{k:d[k]for k in INFO},**{p:int(z[p]['makespan'])for p in policies(d)},'state':d['state'],
           'first_step':d['first_step'],'first_type':tagged(d),'gap_at_first':d['gap_at_first'],
           'repeat_count':int(d['repeat_count']),'once_eligible':int(d['once_eligible']),'KCL_eligible':int(d['KCL_eligible']),
           'matched':int(i in match)}
        for metric in metrics(r):
            a,b=METRICS[metric];delta=r[a]-r[b];r[metric]=delta
            contrasted.append(dict(pair_id=i,block=d['block'],family=d['family'],supply=d['supply'],
                  contrast=metric,baseline=a,variant=b,T_base=r[a],T_variant=r[b],gain=delta,relative_pct=100*delta/r[a]))
        r['opposite']=int(r['G_1']*r['G_plus']<0)
        check(r['G_R']==r['G_1']+r['G_plus'] and (r['state'] or r['G_1']==r['G_plus']==0) and
              (d['next_state'] or r['G_plus']==0),'effect decomposition')
        grid.append(r)
    table(out/'runs.csv',data,fields);table(out/'failures.csv',[r for r in data if r['status']!='complete'],fields)
    for name in ('divergence','f2_checks','opportunities'):
        table(out/(name+'.csv'),concat(name,stages))
    table(out/'makespans.csv',grid);table(out/'contrasts.csv',contrasted)
    g=groups(grid,match);table(out/'by_group.csv',g)
    table(out/'summary.csv',[r for r in g if r['axis']=='all' and r['width']=='*'])
    eff=effect_records(grid);table(out/'circuit_effects.csv',eff)
    arms=defaultdict(list)
    for r in eff:
        for name in ('*',r['family']):arms[r['block'],r['supply'],name,r['contrast']].append(r)
    circs=[]
    for (b,s,f,ct),part in sorted(arms.items()):
        cnt=Counter(r['agreement']for r in part)
        circs.append(dict(block=b,supply=s,family=f,contrast=ct,circuits=len(part),
            mean_gain=mean(r['mean_gain'] for r in part), **{k:cnt[k]for k in ('both_win','both_loss','both_tie','one_tie','opposite')}))
    table(out/'circuit_summary.csv',circs)
    if not prior:
        p=primary(grid,eff);save(out/'primary.json',p)
        print('NEW F1',p['primary_mean'],p['ci95'],p['recommend_repeat'])
    print('verified',len(data),'records',len(grid),'conditions',len(contrasted),'contrasts')
    for r in g:
        if r['axis']=='all' and r['width']=='*' and r['supply']=='F1' and r['contrast']=='G_R':
            print(r['block'],r['family'],r['wins'],r['ties'],r['losses'],r['mean_gain'])
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--prior',action='store_true');build(a.parse_args().prior)
