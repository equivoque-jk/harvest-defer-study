"""Render the four observed schedules of the first matched head with unchanged centre."""
import gzip, json
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.font_manager import FontProperties
from common_e import ROOT, check, read, file_sha, loadcsv, table

def main():
    out=ROOT/'e3_tail'
    x=next(r for r in loadcsv(ROOT/'matched_supports.csv') if r['same_center_support']=='1' and r['a']=='7')
    grid={r['pair_id']:r for r in read(ROOT/'grid.json')['cases']}
    lookup={(r['pair_id'],r['policy']):r for r in loadcsv(ROOT/'runs.csv')}
    ink='#153245';gray='#51687a';colors=['#00776a','#295f97','#995028']
    font='/System/Library/Fonts/AppleSDGothicNeo.ttc'
    fp=FontProperties(fname=font)
    fig,ax=plt.subplots(figsize=(13,8.35))
    fig.subplots_adjust(left=.025,right=.975,bottom=.02,top=.98)
    ax.set(xlim=(0,17.3),ylim=(17.05,0));ax.axis('off')
    def label(x,y,s,n=12,col=ink,align='left',bold=False,kr=True):
        ax.text(x,y,s,va='center',ha=align,fontproperties=fp if kr else None,
                fontsize=n,fontweight='bold' if bold else 'normal',color=col)
    label(.25,.64,'같은 첫 충돌에서 두 잎의 후속 경로를 바꾸면 승자가 바뀐다',22)
    label(.25,1.51,x['template']+'   /   compact · 3포트 F1   /   중심 A는 7개, 잎 B와 C는 각각 6개 연산을 수행한다. 색칠한 칸은 그 시점에 완료된 연산이다.',12,gray)
    records=[]
    for j,t in enumerate(('parallel','serial')):
        y=2.64+6.95*j
        i=x[t+'_id']
        c=grid[i]
        roles=list(c['roles'])
        roles.insert(0,roles.pop(c['center']))
        label(.24,y,('두 잎이 함께 전진할 수 있을 때','두 잎의 후속 연산이 한 번에 하나씩만 진행될 때')[j],16)
        label(16.97,y,('K 우선이 1 step 빠름','C 우선이 1 step 빠름')[j],15,colors[0] if j==0 else colors[2],'right')
        label(.28,y+.75,'우선순위',11,gray)
        label(2.64,y+.75,'사슬',11,gray,'center')
        for u in range(12):
            label(3.79+u*.985,y+.75,str(u),11,gray,'center',kr=False)
        label(16.08,y+.75,'총 step',11,gray,'center')
        for k,p in enumerate(('KCL','CKL')):
            y0=y+1.42+2.41*k
            r=lookup[i,p]
            check(file_sha(Path(r['raw_file']))==r['raw_sha256'],'raw')
            with gzip.open(r['raw_file']) as src:
                raw=json.load(src)
            commits={e['operation']:e['step'] for e in raw['schedule']}
            check(len(commits)==19 and int(r['makespan'])==max(commits.values())+1,'progress')
            label(.29,y0+.68,p,14,ink,bold=True,kr=False)
            label(16.08,y0+.68,r['makespan'],18,ink,'center',True,False)
            for l,group in enumerate(roles):
                ts={commits[idx]:w+1 for w,idx in enumerate(group)}
                label(2.64,y0+.66*l,'ABC'[l],12,colors[l],'center',True,False)
                for u in range(12):
                    if u>=int(r['makespan']):continue
                    a,b=3.79+u*.985,y0+.66*l
                    ax.add_patch(FancyBboxPatch((a-.45,b-.28),.90,.56,boxstyle='round,pad=0,rounding_size=.065',
                              linewidth=0,facecolor=colors[l] if u in ts else '#eaf0f4'))
                    if u in ts:
                        label(a,b,str(ts[u]),10,'white','center',True,False)
                        records.append(dict(template=c['template'],mode=t,pair_id=i,policy=p,run_id=r['run_id'],
                         step=u,chain='ABC'[l],position=ts[u],operation=group[ts[u]-1],T=r['makespan']))
        if j==0:ax.plot([.24,16.98],[y+5.94]*2,color='#cedae0',lw=1)
    label(.26,16.12,'가로축은 0부터 센 실행 step이고, 칸 안의 숫자는 각 사슬에서 완료한 순서다. 회색 칸은 해당 사슬의 연산이 실행되지 않은 step이다.',11,gray)
    label(.26,16.69,'두 조건에서 최초 경로, 사슬 길이, 중심 사슬의 모든 지지집합을 고정했다. KCL은 K를, CKL은 혼잡 셀 수를 먼저 비교한다.',11,gray)
    check(len(records)==76,'number of operations')
    table(out/'timeline.csv',records)
    fig.savefig(out/'timeline.png',dpi=170)
    plt.close(fig)
if __name__=='__main__':
    main()
