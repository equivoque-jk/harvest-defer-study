"""Descriptive breakdown of pre-specified cohorts: D §2.2 and subsequent new F1 outcomes."""
from common_f import *
from statistics import mean
if __name__=='__main__':
    d={v['pair_id']:v for v in rows(BASE/'E/d_review/first_divergence.csv')}
    full=rows(F/'makespans.csv')
    parts=defaultdict(list)
    for v in full:
        if v['supply']!='F1' or v['block'] not in ('D','NEW'):continue
        i=v['pair_id'];block=v['block']
        if block=='D':
            prev=d[i]
            if not v['state']:tag='never'
            elif v['state']==prev['common_state_id']:
                check(prev['outcome']=='끝점 하나 실행','prior branch')
                tag='at_KCL_CKL_split'
            else:
                check(int(v['first_step'])>int(prev['step']),'prior order')
                tag='after_KCL_CKL_split'
        else:tag=v['first_type']
        for f in (v['family'],'all'):
            parts[block,f,tag].append(v)
    check(len(parts['D','all','at_KCL_CKL_split'])==57 and len(parts['D','all','after_KCL_CKL_split'])==64,'D groups')
    results=[]
    for (b,f,t),g in sorted(parts.items()):
        for m in ('G_1','G_plus','G_R'):
            v=[int(x[m])for x in g]
            a=dict(block=b,family=f,group=t,metric=m,conditions=len(g),circuits=len({x['instance']for x in g}),
                   saved=sum(v),mean_gain=mean(v),wins=sum(k>0 for k in v),ties=v.count(0),losses=sum(k<0 for k in v))
            results.append(a)
            if f=='all':print(b,t,m,len(v),a['saved'],a['wins'],a['ties'],a['losses'])
    table(F/'first_split.csv',results)
