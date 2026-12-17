"""Post-audit trace totals. No labels, fitting or changes to locked outputs."""
from common_f import BASE, rows, read, check, rawrow, save, table, Counter, defaultdict
from statistics import mean,median
import numpy as np
B=BASE/'G2b'
def main():
    check(read(B/'audit.json')['passed'],'audit required')
    counters=defaultdict(Counter)
    for r in rows(B/'main/runs.csv'):
        if r['mode']!='AB':continue
        z=rawrow(r)
        for ev in z['previews']:
            for arm,b in ev['arms'].items():
                t=dict(events=1, newly_ready=len(b['opened']),joins=len(b['joins']),jointly_opened=len(b['joint']),
                   new_admitted=len(b['new_admitted']),new_committed=len(b['new_committed']),
                   new_conflict_pairs=len(b['new_conflicts']),any_new=int(bool(b['opened'])),
                   any_new_conflict=int(bool(b['new_conflicts'])), any_conflict=int(bool(b['decisions'])),
                   any_initial=int(ev['features']['initial_over_'+arm]>0),
                   resolved=int(not b['decisions'] and ev['features']['initial_over_'+arm]>0),
                   reroutes=b['packing']['stats']['reroutes'],admitted=len(b['admission']['admitted']),
                   committed=len(b['schedule']),over_after=ev['features']['o_'+arm],
                   over_before=ev['features']['initial_over_'+arm])
                check(t['new_committed']<=t['new_admitted']<=t['newly_ready'] and
                      t['committed']==ev['features']['n_'+arm],'counts')
                for key in (r['block'],'ALL'):counters[key,arm].update(t)
    check(sum(counters['ALL',a]['resolved']for a in ('A','BC'))==1127,'reroute controls')
    table(B/'branch_totals.csv',[dict(block=k,arm=a,**v)for (k,a),v in sorted(counters.items())])
    data=rows(B/'main/cost.csv')
    summary=[]
    for group,rr in [('ALL',data)]+[(v,[r for r in data if r[k]==v])for k,v in
                   [('width','32'),('width','40'),('first','OFF'),('first','AB')]]:
        out={'group':group,'conditions':len(rr)}
        for k in 'OFF ON delta ratio ms_per_event extra_calls reroutes time_total time_pred_setup time_clone_apply time_dag_admit time_routing_A time_routing_BC time_summarize'.split():
            x=[float(r[k])for r in rr]
            out[k+'_sum']=sum(x)
            out[k+'_mean']=mean(x)
            out[k+'_median']=median(x)
            out[k+'_q25'],out[k+'_q75']=np.percentile(x,[25,75])
        out['pooled_delta_pct']=100*out['delta_sum']/out['OFF_sum']
        summary.append(out)
    table(B/'cost_summary.csv',summary)
    print('descriptive counts',len(counters),len(summary))
if __name__=='__main__':main()
