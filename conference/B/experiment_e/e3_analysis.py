"""Three-route priority study. Reports whole-schedule effects by paired contrasts."""
from pathlib import Path
from collections import Counter,defaultdict
import json,csv,gzip,itertools,statistics as st,hashlib
from common_e import ROOT,table,read,loadcsv,file_sha,save,check
OUT=ROOT/'e3'
PAIRS={'P0':('KC','CK'),'P1':('KCL','CKL')}
def measure(raw,c,policy):
    head=c['center'];leaf=c['leaf']
    roles=c['roles']
    owner={i:k for k,ids in enumerate(roles) for i in ids}
    name={head:'A',leaf:'B',3-head-leaf:'C'}
    s=defaultdict(list)
    for h in raw['schedule']:s[h['step']].append(h['operation'])
    first=raw['decisions'][0];cs=first['candidates']
    a,b,z=(roles[i][0] for i in (head,leaf,3-head-leaf))
    k={w['operation']:w['criticality'] for w in cs}
    gap=k[a]-max(k[b],k[z])
    check(gap==c['gap'] and len(cs)==3 and sum(c['lengths'])==32,'head gap or size')
    check(all([y['operation'] for y in raw['schedule']if owner[y['operation']]==i]==ls for i,ls in enumerate(roles)),'role order')
    d0=[d['chosen']for d in raw['decisions'] if d['step']==0]
    if policy[0]=='C':
        check(d0==[a] and set(s[0])=={b,z},'C center removal')
    elif gap>0:check(s[0]==[a] and set(d0)=={b,z},'strict center protection')
    if gap<0 and policy[0]=='K':check(a not in s[0],'protect wrong branch')
    if c['cooldown']==2:
        check(all(len(d['candidates'])==2 and len(set(q['conflict_count']for q in d['candidates']))==1
                  for d in raw['decisions'][1:]),'F2 opportunity violation')
    time={d['operation']:d['step']for d in raw['schedule']}
    streak=0;last={};lengths=Counter();dropped=Counter()
    for d in raw['decisions']:
        i,t=d['chosen'],d['step'];dropped[i]+=1
        lengths[i]=1+lengths[i] if last.get(i)==t-1 else 1
        last[i]=t;streak=max(streak,lengths[i])
    return dict(policy=policy,T=raw['makespan'],t0_drop=''.join(name[owner[i]]for i in d0),
            t0_commit=''.join(sorted(name[owner[i]]for i in s[0])),t0_count=len(s[0]),center_done=int(a in s[0]),
            center_dropped_after_leaf=int(len(d0)>1 and d0[0]!=a and a in d0[1:]),
            post_drop_steps=raw['drop_steps']-1,post_drops=raw['defers']-len(d0),longest_streak=streak,
            max_defers=max(dropped.values()),throughput=32/raw['makespan'],
            **{name[i]+'_steps':[time[o]for o in ls] for i,ls in enumerate(roles)},
            **{name[i]+'_first':time[ls[0]]for i,ls in enumerate(roles)},
            **{name[i]+'_last':time[ls[-1]]for i,ls in enumerate(roles)},
            full_first_id=first['common_state_id'],run_id=raw['run_id'])
def ag(g):
    v=[e['P']for e in g]
    return dict(conditions=len(v),templates=len({e['template'] for e in g}),K_wins=sum(x>0 for x in v),
        ties=v.count(0),C_wins=sum(x<0 for x in v),mean=st.mean(v),median=st.median(v),
        low=min(v),high=max(v),K_center=sum(e['K_center_done']for e in g),
        K_leaf_only=sum(e['K_center_dropped_after_leaf'] for e in g),
        split0=sum(e['K_t0_drop']!=e['C_t0_drop'] for e in g),
        mean_K_post_drops=st.mean(e['K_post_drops']for e in g),
        mean_C_post_drops=st.mean(e['C_post_drops']for e in g))
def chart(g):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.font_manager import FontProperties
    font=FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
    ink='#172f44';gray='#496579'
    plt.rcParams.update({'axes.unicode_minus':False,'font.family':'DejaVu Sans','text.color':ink,'xtick.color':gray,'ytick.color':gray})
    cmap=LinearSegmentedColormap.from_list('priority',['#b14520','#f5f6f5','#047567'])
    x=[-8,-4,-2,0,2,4,8];y=[1,2,4,8]
    mat={}
    for supply,pair in itertools.product(['F1','F2'],PAIRS):
        mat[supply,pair]=np.array([[g[(supply,pair,j,i)]['mean'] for j in x]for i in y])
    scale=max(np.abs(m).max()for m in mat.values())
    fig,axes=plt.subplots(2,2,figsize=(13.6,8.6))
    fig.subplots_adjust(left=.094,bottom=.157,right=.965,top=.80,hspace=.45,wspace=.20)
    fig.text(.05,.926,'중심 연산을 보호할 때와 두 잎을 함께 실행할 때',fontproperties=font,fontsize=23)
    fig.text(.05,.867,'평균 단축량(step) = C 우선 시간 - K 우선 시간        양수는 K 우선, 음수는 C 우선이 유리하다.',fontproperties=font,fontsize=13,color=gray)
    for (supply,pair),ax in zip(mat,axes.flat):
        m=mat[supply,pair]
        ax.imshow(m,vmin=-scale,vmax=scale,cmap=cmap,aspect='auto')
        ax.set_title(supply+'    '+('CK vs KC' if pair=='P0' else 'CKL vs KCL'),loc='left',fontweight='bold',fontsize=13,pad=9)
        ax.set_xticks(range(len(x)),[str(i)for i in x]);ax.set_yticks(range(len(y)),[str(i)for i in y])
        ax.set_xticks(np.arange(.5,6.5),minor=True);ax.set_yticks(np.arange(.5,3.5),minor=True)
        ax.grid(which='minor',color='white',lw=2)
        for j,i in np.ndindex(m.shape):
            v=m[j,i]
            ax.text(i,j,f'{v:+.2f}' if v else '0',ha='center',va='center',fontsize=11,
                    color='white' if abs(v)>.63*scale else ink,weight='bold')
        for sp in ax.spines.values():sp.set_visible(False)
        ax.tick_params(which='both',length=0,pad=7)
    fig.text(.026,.49,'머리와 같은 지지집합을 쓰는 연산 수',fontproperties=font,rotation='vertical',va='center',fontsize=13)
    fig.text(.529,.083,'중심 사슬 길이 - 더 긴 잎 사슬 길이',fontproperties=font,ha='center',fontsize=13)
    fig.text(.052,.029,'각 칸은 머리 배치 12개의 평균이다. 격차 +8은 두 잎 길이가 같아 12조건, 나머지는 잎을 서로 바꿔 24조건이다.',fontproperties=font,fontsize=11,color=gray)
    fig.savefig(OUT/'priority.png',dpi=155);plt.close(fig)
def main():
    OUT.mkdir(exist_ok=True)
    cases={v['pair_id']:v for v in read(ROOT/'grid.json')['cases'] if v['block']=='E3'}
    runs=defaultdict(dict); records=[];traces=[];summ=[];group=defaultdict(list)
    for r in loadcsv(ROOT/'runs.csv'):
        if r['block']!='E3':continue
        c=cases[r['pair_id']];p=r['policy'];path=Path(r['raw_file'])
        check(file_sha(path)==r['raw_sha256'] and r['status']=='complete','bad run')
        res=measure(json.load(gzip.open(path)),c,p)
        runs[r['pair_id']][p]=res;traces.append(dict(pair_id=r['pair_id'],**res))
    for pid,c in cases.items():
        t=runs[pid]
        check(len({u['full_first_id'] for u in t.values()})==1,'different initial state')
        for k,(x,y)in PAIRS.items():
            a,b=t[x],t[y]
            row={s:c[s] for s in ('template','pair_id','layout','gap','repeat','leaf','supply')}
            row.update(contrast=k,P=b['T']-a['T'],**{p+'_'+f:u[f] for p,u in [('K',a),('C',b)]
                       for f in ['T','t0_drop','t0_commit','center_done','center_dropped_after_leaf','post_drops','post_drop_steps','longest_streak']})
            records.append(row)
            group[c['supply'],k,c['gap'],c['repeat']].append(row)
    check(len(records)==2496 and len(traces)==4992,'grid count')
    cells={k:ag(v)for k,v in group.items()}
    for key,expected in cells.items():
        check(expected['templates']==12 and expected['conditions']==(12 if key[2]==8 else 24),'cell count')
    for s,k in itertools.product(['F1','F2'],PAIRS):
        sub=[x for x in records if x['supply']==s and x['contrast']==k]
        for factor,vals in [('all',['all']),('gap',[-8,-4,-2,0,2,4,8]),('repeat',[1,2,4,8]),('K_t0_commit',['A','B','C','BC']),('layout',['compact','spaced']),('strict',['positive','nonpositive'])]:
            for val in vals:
                if factor=='all':z=sub
                elif factor=='strict':z=[r for r in sub if (r['gap']>0)==(val=='positive')]
                else:z=[r for r in sub if r[factor]==val]
                if z:summ.append(dict(supply=s,contrast=k,axis=factor,value=val,**ag(z)))
    table(OUT/'contrasts.csv',records);table(OUT/'traces.csv',traces);table(OUT/'groups.csv',summ)
    table(OUT/'cells.csv',[dict(supply=s,contrast=k,gap=h,repeat=r,**res)for (s,k,h,r),res in sorted(cells.items())])
    chart(cells)
    print('E3',len(records),'contrasts',len(cells),'cells')
if __name__=='__main__':main()
