"""Exploratory illustration, selected after validating the old E3 cohort.
No changes to the primary estimation or case-selection rule.
"""
from common_f import *
from matplotlib.patches import FancyBboxPatch,Rectangle
from figures_f import plt,ink,teal,rust,blue,muted,lbl,finish

def main():
    src=F/'prior_summary'
    candidates=[r['pair_id']for r in rows(src/'makespans.csv')
                if r['block']=='E3' and r['supply']=='F1' and int(r['G_R'])<0]
    check(candidates==['E3-s3_0126-2a5aa82bef3fce'],'sole E3/F1 loss')
    k=candidates[0]
    c=next(i for i in read(F/'prior_grid.json')['cases'] if i['pair_id']==k)
    roles=['A' if j==c['center'] else 'B' if j==c['leaf'] else 'C' for j in range(3)]
    owner={x:lab for lab,r in zip(roles,c['roles']) for x in r}
    z={r['policy']:rawrow(r)for r in rows(src/'runs.csv')if r['pair_id']==k}
    out=F/'e3_example';out.mkdir(exist_ok=True)
    records=[];data=[]
    fig,ax=plt.subplots(figsize=(14.3,7.8));ax.set(xlim=(0,31),ylim=(17.9,0));ax.axis('off')
    fig.subplots_adjust(left=.02,right=.98,top=.985,bottom=.015)
    lbl(ax,.65,.8,'첫 8 step에서 앞선 반복형이 한 step 늦게 끝난 이유',22)
    lbl(ax,.65,1.8,'E3 · F1  /  s3_0126  /  총 32개 연산      중심 A는 8개, 긴 잎 B는 16개, 짧은 잎 C는 8개다. 색칠한 칸은 완료 순서를 나타낸다.',12,muted)
    ax.add_patch(Rectangle((4.47,2.48),8,11.68,facecolor='#eef5fa',edgecolor='none'))
    ax.plot([12.47]*2,[2.48,14.16],color=blue,lw=1.3,ls='dashed')
    lbl(ax,.68,2.99,'정책',11,muted)
    lbl(ax,29.65,2.99,'총 step',11,muted,'center')
    for t in range(24):
        ax.text(4.97+t,2.99,str(t),ha='center',va='center',fontsize=10.8,weight='bold' if t==8 else 'normal',color=blue if t==8 else muted)
    for j,p in enumerate(['KCL',ONCE,REPEAT]):
        raw=z[p];y=4.11+3.69*j
        T=raw['makespan'];fin=defaultdict(dict)
        for q in raw['schedule']:
            lab=owner[q['operation']]
            fin[lab][q['step']]=len(fin[lab])+1
            records.append(dict(policy=p,run_id=raw['run_id'],step=q['step'],chain=lab,ordinal=fin[lab][q['step']],operation=q['operation'],port=q['terminals'][0]))
        early=sum(q['step']<8 for q in raw['schedule'])
        evt=next(e for e in raw['decisions']if e['step']==8)
        cells={owner[v['operation']]:set(map(tuple,v['route_cells']))for v in evt['active_routes']}
        ab=sorted(cells['A']&cells['B'])
        ports={owner[v['operation']]:v['terminals'][0] for v in evt['active_routes']}
        check(early==[9,10,16][j] and T==[23,22,24][j] and ab==([ (7,6) ] if j==2 else []),'E3 trace')
        data.append(dict(policy=p,completed_before_step8=early,remaining=32-early,ports_at_step8=ports,
                         AB_shared_cells_step8=ab,makespan=T,active_routes_step8=evt['active_routes']))
        ax.text(.68,y+.49,p,fontsize=12,weight='bold')
        lbl(ax,.68,y+1.23,'초반 '+str(early)+'개 완료',10.4,muted)
        ax.text(29.65,y+.81,str(T),ha='center',va='center',weight='bold',fontsize=17)
        for l,(lab,col) in enumerate(zip('ABC',(teal,blue,rust))):
            rowy=y+.87*l
            ax.text(4.02,rowy,lab,ha='center',va='center',color=col,weight='bold',fontsize=12)
            for t in range(T):
                ax.add_patch(FancyBboxPatch((4.52+t,rowy-.36),.9,.72,boxstyle='round,pad=0,rounding_size=.08',
                            ec='none',fc=col if t in fin[lab] else '#e2eaef'))
                if t in fin[lab]:
                    ax.text(4.97+t,rowy,str(fin[lab][t]),ha='center',va='center',color='white',size=10.5,weight='bold')
    lbl(ax,.68,14.92,'점선은 step 8의 시작이다. KCL과 일회형에서는 B가 포트 mT12를 받아 A와 함께 실행된다.',12)
    lbl(ax,.68,15.89,'반복형에서는 C가 끝나고 B가 mT7을 쓴다. A와 B가 셀 (7, 6)에서 충돌하고 남은 16개 연산이 한 번에 하나씩 실행된다.',12)
    lbl(ax,.68,17.12,'기존 합성 회로에서 반복형이 KCL보다 늦은 1건을 사후에 골랐다. 회색은 해당 사슬이 쉬는 step이다.',11,muted)
    finish(fig,out,'schedule')
    table(out/'operations.csv',records)
    save(out/'routes.json',dict(pair_id=k,selection='Post hoc: sole E3 F1 repeat loss',profiles=data))
if __name__=='__main__':main()
