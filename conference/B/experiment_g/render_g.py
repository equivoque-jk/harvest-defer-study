"""Display verified endpoint summaries. No new scheduling, model fitting or prediction."""
import plot_g as p
from plot_g import box,lab,val,ink,gray,teal,orange,Rectangle,pale,out,save
from common_f import BASE,check,read,rows,sha,Counter,table
from pathlib import Path
G=BASE/'G'
def layout():
    rr=rows(G/'circuit_effects.csv')
    fig,ax=p.box()
    p.lab(ax,3,93,'같은 회로에서 배치에 따라 달라진 첫 선택의 결과',23)
    p.lab(ax,3.1,84.5,'벤치마크 F1 · D와 F NEW 합계 160회로     /     행은 compact, 열은 spaced에서의 승패를 나타낸다. 각 칸의 숫자는 회로 수다.',12.5,p.gray)
    s=lambda x:(int(x)>0)-(int(x)<0)
    labels=['BC 승','차이 0','A 승']
    for j,(f,title) in enumerate((('qaoa','QAOA'),('harvest_random','Harvest random'))):
        sub=[x for x in rr if x['family']==f and x['supply']=='F1']
        cnt=Counter((1-s(x['compact']),1-s(x['spaced']))for x in sub)
        check(sum(cnt.values())==80,'paired')
        x0=3.7+j*49
        p.val(ax,x0,73.5,title+'   /   80',14.8,p.ink,'bold','left')
        p.lab(ax,x0+41.5,73.5,'우위 역전 '+str(cnt[0,2]+cnt[2,0])+'개',12,p.navy,'right')
        for i,label in enumerate(labels):
            p.lab(ax,x0+14.1+i*11.3,62.5,label,12,p.gray,'center')
            p.lab(ax,x0+.25,53.5-12.05*i,label,12,p.gray)
            for k in range(3):
                x=x0+14.1+k*11.3;y=53.5-12.05*i
                col=p.navy if abs(i-k)==2 else p.teal if i==k==0 else p.orange if i==k==2 else p.pale
                ax.add_patch(p.Rectangle((x-5.43,y-5.6),10.86,11.2,fc=col,ec='none'))
                p.val(ax,x,y,str(cnt[i,k]),17,p.ink if col==p.pale else 'white','bold')
    p.lab(ax,3.3,13,'남색 두 칸은 배치가 바뀌었을 때 승자가 뒤집힌 회로다. 녹색은 두 배치 모두 BC가, 주황색은 두 배치 모두 A가 빠른 경우다.',12,p.gray)
    p.lab(ax,3.3,6.6,'차이 0에는 실제 동률과 개입 대상 없음이 모두 들어간다. 회로별 대상 유무는 circuit_effects.csv에 따로 기록했다.',11.5,p.gray)
    p.save(fig,'layout')
def gap():
    sample=[r for r in rows(G/'pairs.csv') if r['block'] in ('D','NEW') and r['supply']=='F1' and r['exposed']=='1']
    out=[]
    for blk in ('D','NEW','BENCH'):
        for fam in ('*','qaoa','harvest_random'):
            v=[a for a in sample if blk in (a['block'],'BENCH') and fam in (a['family'],'*')]
            for key,nums in [('0-2',range(3)),('3+',range(3,100000))]:
                y=[int(a['Y'])for a in v if int(a['center_gap'])in nums]
                out.append(dict(block=blk,family=fam,posthoc_gap=key,n=len(y),BC_wins=sum(a>0 for a in y),
                                ties=y.count(0),A_wins=sum(a<0 for a in y),net=sum(y),mean=sum(y)/len(y) if y else None))
    check(sum(a['n'] for a in out if a['block']=='BENCH'and a['family']=='*')==240,'complete posthoc stratification')
    table(G/'descriptive_gap.csv',out)
def ceiling(g):
    fig,ax=box()
    lab(ax,3,93,'상황별로 완벽하게 골랐을 때 더 줄일 수 있는 시간',23)
    lab(ax,3.1,84,'색 막대는 각각 한 가지 결정을 고수할 때 놓치는 평균 시간이다. 두 막대 중 짧은 쪽이 상태별 선택의 추가 이득 상한이다.',12.6,gray)
    for x,c,k in [(4,teal,'항상 A를 고르면 놓치는 시간'),(34,orange,'항상 BC를 고르면 놓치는 시간')]:
        ax.add_patch(Rectangle((x,74.7),1.8,3,fc=c,ec='none'));lab(ax,x+2.6,76.2,k,11.4,gray)
    lab(ax,77.4,76,'더 빠른 고정 선택',11,gray,'center');lab(ax,92,76,'상한 (step)',11,gray,'center')
    keys=[('D','qaoa'),('NEW','qaoa'),('D','harvest_random'),('NEW','harvest_random')]
    scale=max(float(g[b,f][v])/80 for b,f in keys for v in ('X','Z')) or 1
    for j,(b,f) in enumerate(keys):
        r=g[b,f];y=64-12.8*j
        val(ax,3.4,y+1.8,'QAOA' if f=='qaoa'else 'Harvest random',12.4,ink,'bold','left')
        val(ax,3.4,y-2.4,b if b=='D'else 'F NEW',10,gray,'normal','left')
        for k,co,d in (('X',teal,1.95),('Z',orange,-1.95)):
            t=int(r[k])/80;w=40*t/scale
            ax.add_patch(Rectangle((22,y+d-1.37),w,2.74,fc=co))
            val(ax,23+w,y+d,f'{t:.4f}',10.4,co,'bold','left')
        val(ax,77.4,y,r['best_fixed'],12,gray,'bold')
        val(ax,92,y,f"{float(r['oracle_all']):.4f}",14.8,ink,'bold')
        ax.plot([3,96],[y-6.5]*2,color=pale)
    lab(ax,3.4,11.8,'한 조건에서 최초로 중심을 실행할 한 순간만 바꾼다. 두 선택의 실제 완료 시간을 모두 아는 경우로 계산한 상한이다.',11.8,gray)
    lab(ax,3.4,5.5,'각 행은 대상이 없는 경우를 포함한 80조건이다. 실제 예측기의 성능 및 여러 번 적용한 결과는 측정하지 않았다.',11.8,gray)
    save(fig,'oracle')
def main():
    check(all(sha(k)==v for k,v in read(G/'analysis_lock.json')['files'].items()),'frozen analysis')
    p.out.mkdir(exist_ok=True);g=p.panels()
    p.amount=lambda x:f'{float(x):+.4f}' if float(x) else '0.0000'
    p.first(g)
    ceiling(g)
    layout();gap()
if __name__=='__main__':main()
