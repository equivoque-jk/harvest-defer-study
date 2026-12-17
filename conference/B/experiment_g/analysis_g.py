"""Frozen G0/G1 analysis, no predictors and no later-event counterfactuals."""
from common_f import BASE, INFO, read,rows,save,table,sha,check,digest,Counter,defaultdict
from statistics import mean,median
G=BASE/'G'
FAMILIES=('qaoa','harvest_random')
REAL=('D','NEW')
def summarize(part):
    exposed=[p for p in part if p['exposed']]
    ys=[p['Y']for p in exposed]
    n=len(part);e=len(exposed)
    x=sum(max(y,0) for y in ys);z=sum(max(-y,0)for y in ys)
    t0=sum(p['T_A']for p in part)
    t1=sum(p['T_BC']if p['exposed'] else p['T_A'] for p in part)
    perfect=sum(min(p['T_A'],p['T_BC'])if p['exposed']else p['T_A'] for p in part)
    check(min(x,z)==min(t0,t1)-perfect and sum(ys)==t0-t1==x-z and perfect==t0-x,'oracle')
    real=part[0]['block'] in REAL
    return dict(conditions=n,exposed=e,unexposed=n-e,circuits=len({p['instance']for p in part}) if real else '',
        exposed_circuits=len({p['instance']for p in exposed})if real else '',templates=len({p['template']for p in part})if not real else '',
        BC_wins=sum(y>0 for y in ys),ties=ys.count(0),A_wins=sum(y<0 for y in ys),
        mean_A=t0/n,mean_switch=t1/n,mean_perfect=perfect/n,
        X=x,Z=z,sum_gain=x-z,mean_gain=(x-z)/n,mean_exposed=mean(ys) if ys else None,
        median_exposed=median(ys) if ys else None,min_Y=min(ys)if ys else None,max_Y=max(ys)if ys else None,
        relative_pct=mean(100*p['gain']/p['T_A'] for p in part),
        BC_wins_if_changed=sum(y>0 for y in ys)/(e-ys.count(0)) if e>ys.count(0) else None,
        best_fixed='A' if t0<t1 else 'BC' if t0>t1 else 'tie',
        oracle_all=min(x,z)/n,oracle_exposed=min(x,z)/e if e else None)
def subsets(pairs):
    cat=defaultdict(list)
    for p in pairs:
        real=p['block'] in REAL
        blocks=(p['block'],'BENCH')if real else (p['block'],)
        axes=[('all','all'),('layout',p['layout'])]
        if p['exposed']:
            axes.extend([('gap_type',p['gap_type']),('center_gap',str(p['center_gap'])),
                ('first_P3',str(p['first_p3'])),('earlier_F',str(int(p['F_before']>0)))])
        if real:
            axes.extend([('width',p['width']),('width_layout',p['width']+'_'+p['layout'])])
        else:
            axes.append(('template',p['template']))
            if p['block']=='E3':
                axes.extend([('initial',p['gap']),('r',p['repeat']),('initial_r',p['gap']+'/'+p['repeat'])])
            elif p['block']=='E3t':
                axes.extend([('tier',p['tier']),('tier_mode',p['tier']+'_'+p['mode'])])
                if p['matched']:axes.extend([('matched','yes'),('matched_type',p['mode']+'/'+p['a'])])
        for b in blocks:
            for f in (('*',p['family'])if real else ('*',)):
                for axis,value in axes:cat[b,p['supply'],f,axis,value].append(p)
    return [dict(block=b,supply=s,family=f,axis=t,value=v,**summarize(p))for (b,s,f,t,v),p in sorted(cat.items())]
def circuits(pairs):
    by=defaultdict(dict)
    for p in pairs:
        if p['block'] in REAL:
            by[p['block'],p['supply'],p['family'],p['width'],p['seed'],p['instance']][p['layout']]=p
    records=[]
    for (block,s,f,w,seed,i),pair in sorted(by.items()):
        a,b=pair['compact'],pair['spaced']
        x,y=a['gain'],b['gain']
        label=('opposite' if x*y<0 else 'both_zero' if x==y==0 else 'one_zero' if x*y==0
               else 'both_BC' if x>0 else 'both_A')
        records.append(dict(block=block,supply=s,family=f,width=w,seed=seed,instance=i,
            compact_exposed=a['exposed'],spaced_exposed=b['exposed'],compact=x,spaced=y,
            mean_gain=(x+y)/2,signs=label,both_targets=int(a['exposed'] and b['exposed'])))
    return records
def main():
    baselines=rows(G/'G0/runs.csv');alts=rows(G/'G1/runs.csv')
    for stage,data in (('G0',baselines),('G1',alts)):
        proof=read(G/stage/'validation.json')
        check(proof['passed'] and proof['index_sha256']==sha(G/stage/'runs.csv'),'stage '+stage)
    runs=baselines+alts
    check(len({v['run_id']for v in runs})==len(runs)==3041 and all(r['status']=='complete' for r in runs),'coverage')
    check(not any(x['run_id'] in {r['run_id']for r in runs}for x in rows(G/'pilot/runs.csv')),'pilot inclusion')
    grid=read(G/'grid.json')
    detections=rows(G/'G0/detected.csv')
    divergence={x['pair_id']:x for x in rows(G/'G1/divergence.csv')}
    alt={x['pair_id']:x for x in alts}
    check(len(detections)==6150 and len(alt)==len(divergence)==1033,'interventions')
    e3t={x[k]for x in rows(BASE/'E/e3_tail/matched.csv') if x['metric']=='P1' and x['both_strict']=='1'
         for k in ('parallel_id','serial_id')}
    pairs=[]
    for a in baselines:
        i=a['pair_id'];ev=grid['events'][i];b=alt.get(i)
        check(a['arm']=='A' and bool(ev)==bool(b) and int(a['interventions'])==0 and int(a['targets'])==len(ev),'baseline')
        ta=int(a['makespan']);y=None;tb=None;kind='none';t={}
        if ev:
            t=ev[0]; d=divergence[i]
            check(b['baseline_run_id']==d['baseline_run_id']==a['run_id'] and d['alternative_run_id']==b['run_id']
               and b['event_id']==d['event_id']==t['event_id'] and t['ordinal']==1 and int(b['interventions'])==1 and
               b['arm']=='BC' and all(a[k]==b[k] for k in INFO+['input_sha256','dag_sha256','layout_sha256','source_run_id']),'pair '+i)
            tb=int(b['makespan']);y=ta-tb;kind='strict' if t['gap']>0 else 'tie'
            check(y==int(d['Y']) and t['state']==d['common_state_id'] and t['gap']>=0,'endpoint')
        pairs.append(dict(**{k:a[k]for k in INFO},source_run_id=a['source_run_id'],baseline_run_id=a['run_id'],
          alternative_run_id=b['run_id']if b else '',event_id=t.get('event_id',''),exposed=int(bool(ev)),
          matched=int(i in e3t),n_events=len(ev),step=t.get('step'),idx=t.get('idx'),first_p3=int(t['first_p3'])if t else None,
          center=t.get('center'),leaves=t.get('leaves'),center_gap=t.get('gap'),gap_type=kind,F_before=t.get('corrections_before'),
          T_A=ta,T_BC=tb,Y=y,gain=y if ev else 0,outcome='unexposed' if not ev else 'A' if y<0 else 'BC' if y>0 else 'tie'))
    groups=subsets(pairs);summary=[x for x in groups if x['axis']=='all'];cr=circuits(pairs)
    check(len(cr)==320 and len(pairs)==2008 and sum(x['matched'] for x in pairs)==30,'panels')
    outcomes=[]
    for s in summary:
        if s['block'] not in (*REAL,'BENCH'):continue
        rr=[x for x in cr if (s['block']=='BENCH' or x['block']==s['block']) and s['supply']==x['supply'] and s['family'] in ('*',x['family'])]
        balance=defaultdict(list)
        for q in rr:balance[q['family'],q['width']].append(q['mean_gain'])
        avg=mean(mean(v)for v in balance.values())
        check(abs(avg-s['mean_gain'])<1e-9 and len(rr)==s['circuits'],'balanced effects')
        signs=Counter(x['signs']for x in rr)
        outcomes.append(dict(block=s['block'],family=s['family'],supply=s['supply'],circuits=len(rr),mean_gain=avg,
                 both_targets=sum(r['both_targets']for r in rr),**{k:signs[k]for k in ('both_BC','both_A','both_zero','one_zero','opposite')}))
    byfam=[]
    for b in ('D','NEW','BENCH'):
        for sup in ('F1','F2'):
            cut={s['family']:s for s in summary if s['block']==b and s['supply']==sup}
            allg=cut['*']; N=allg['conditions']
            family_regret=sum(min(cut[f]['X'],cut[f]['Z']) for f in FAMILIES)
            oracle=allg['oracle_all']
            check(oracle>=family_regret/N,'family conditioned')
            byfam.append(dict(block=b,supply=sup,conditions=N,global_fixed_oracle=oracle,
                family_fixed_oracle=family_regret/N,advantage_of_family_fixed=oracle-family_regret/N))
    table(G/'runs.csv',runs);table(G/'failures.csv',[],list(runs[0]))
    table(G/'pairs.csv',pairs);table(G/'by_group.csv',groups);table(G/'summary.csv',summary)
    table(G/'circuit_effects.csv',cr);table(G/'circuit_summary.csv',outcomes);table(G/'oracle.csv',byfam)
    primary=[s for s in summary if s['supply']=='F1' and s['block'] in ('D','NEW','BENCH')]
    save(G/'primary.json',dict(stage='G1',interpretation='exploratory, first target only',summaries=primary,oracle=byfam))
    print('Pairs',len(pairs),'interventions',len(alt))
    for s in primary:print(s['block'],s['family'],s['exposed'],s['BC_wins'],s['ties'],s['A_wins'],s['mean_gain'],s['oracle_all'])
if __name__=='__main__':main()
