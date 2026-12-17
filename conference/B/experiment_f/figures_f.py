"""Plots in the brief. Read only pre-specified contrasts and the paired sample."""
from common_f import F, ONCE, REPEAT, FULL, table, read, rows, check
import numpy as np
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from matplotlib.colors import LinearSegmentedColormap
ink='#102e42';muted='#496378';teal='#007567';rust='#b54423';blue='#255f9b';pale='#e2ebef'
mpl.rcParams.update({'font.family':'DejaVu Sans','text.color':ink,'axes.labelcolor':ink,'xtick.color':muted,
                    'ytick.color':muted,'axes.unicode_minus':False,'pdf.fonttype':42})
fp=FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
fam=('qaoa','harvest_random')
names=['QAOA','Harvest random']
def lbl(face,x,y,s,size=12,color=ink,ha='left'):
    return face.text(x,y,s,fontproperties=fp,fontsize=size,color=color,ha=ha,va='center')
def finish(fig,out,name):
    fig.savefig(out/(name+'.png'),dpi=165)
    fig.savefig(out/(name+'.pdf'),metadata={'CreationDate':None});plt.close(fig)
def nice(v):
    return ('+' if v>0 else '')+f'{v:.2f}' if v else '0.00'
def gain_figure(r,out):
    fig=plt.figure(figsize=(13,7.2))
    ax=fig.add_axes((0,0,1,1));ax.set(xlim=(0,100),ylim=(0,100));ax.axis('off')
    lbl(ax,4,92,'긴 사슬을 보호하면서 두 잎을 함께 실행한 효과',23)
    lbl(ax,4,84,'새 회로 80개 · F1 · 각 계열 40회로 × 두 배치      |      단축량은 기준 정책의 완료 시간에서 비교 정책의 시간을 뺀 값이다.',12,muted)
    for pos,s,col in [(5,'단축',teal),(14,'동률',pale),(23,'증가',rust)]:
        ax.add_patch(Rectangle((pos,75.8),1.5,2.5,color=col,lw=0));lbl(ax,pos+2,77,s,12,muted)
    lbl(ax,85,77,'평균 단축 (step)',12,muted,'center')
    for j,key in enumerate(fam):
        top=68-29.5*j
        ax.text(4,top,names[j],fontsize=14,weight='bold',va='center')
        for i,(met,t) in enumerate([('G_1','KCL → 일회형'),('G_plus','일회형 → 반복형'),('G_R','KCL → 반복형')]):
            x=next(u for u in r if u['block']=='NEW' and u['supply']=='F1' and u['contrast']==met and u['family']==key)
            saved=float(x['mean_gain']);y=top-6.2-6.7*i
            lbl(ax,5,y,t,12.5)
            start=24
            for col,field in zip((teal,pale,rust),('wins','ties','losses')):
                n=int(x[field]);w=n*50/80
                if n:
                    ax.add_patch(Rectangle((start,y-2.23),w,4.46,facecolor=col))
                    if n>=6:ax.text(start+w/2,y,str(n),fontsize=11.5,ha='center',va='center',weight='bold',color=ink if col==pale else 'white')
                start+=w
            ax.text(85,y,nice(saved),ha='center',va='center',fontsize=14,weight='bold',color=teal if saved>0 else rust if saved<0 else ink)
            ax.text(96,y,' / '.join(x[f] for f in ['wins','ties','losses']),fontsize=9.2,ha='right',va='center',color=muted)
        ax.plot([4,96],[top-24,top-24],lw=1,color=pale)
    lbl(ax,96,77,'단축 / 동률 / 증가',10,muted,'right')
    lbl(ax,4,8,'일회형은 최초 적격 시점에만, 반복형은 적격 시점마다 교정한다. 각 막대는 교정 기회가 없던 입력까지 포함한 80조건이다.',11,muted)
    lbl(ax,4,3.8,'양수는 평균 시간이 줄어든 경우다. 같은 회로의 두 배치를 먼저 평균한 뒤 32·40큐비트 회로에 같은 가중치를 줬다.',11,muted)
    finish(fig,out,'new_f1_effects')
def ranks(p,out):
    fig=plt.figure(figsize=(12.8,6.9));ax=fig.add_axes((0,0,1,1));ax.set(xlim=(0,100),ylim=(0,100));ax.axis('off')
    lbl(ax,4,92,'같은 회로에 여섯 정책을 적용한 평균 완료 시간',22)
    lbl(ax,4,83.5,'신규 F1 · 단위는 logical step      |      막대는 계열별 최단 평균을 기준으로 더 걸린 시간만 표시한다.',12,muted)
    for j,f in enumerate(fam):
        mu=p['families'][f]['mean_times'];low=min(mu.values());hi=max(mu.values())
        tx=4+j*48
        ax.text(tx,73,names[j],fontsize=15,weight='bold')
        base=tx+11
        lbl(ax,tx+38,73.6,'평균',11,muted,'right');lbl(ax,tx+44,73.6,'차이',11,muted,'right')
        for i,k in enumerate(sorted(mu,key=mu.get)):
            y=65-8.3*i
            col=teal if k==REPEAT else blue if k==ONCE else '#8198a9'
            ax.text(tx,y,k,fontsize=12.5,va='center',weight='bold' if k in (REPEAT,ONCE) else 'normal',color=col if k in (REPEAT,ONCE) else ink)
            diff=mu[k]-low
            ax.plot([base,base+19],[y,y],color=pale,lw=1.8,zorder=0)
            x=base+diff/max(hi-low,.001)*19
            ax.plot([base,x],[y,y],color=col,lw=4)
            ax.scatter([x],[y],s=55,color=col)
            ax.text(tx+38,y,f'{mu[k]:.3f}',fontsize=12.1,va='center',ha='right',weight='bold' if not diff else 'normal')
            ax.text(tx+44,y,nice(diff),fontsize=10.6,color=muted,va='center',ha='right')
    ax.plot([4,96],[16,16],color=pale)
    lbl(ax,4,10,'KCL-P3-1은 첫 한 번만 교정하고, KCL-P3는 매번 교정한다. 각 열은 같은 80조건에서 얻은 평균이며 낮을수록 빠르다.',11.5,muted)
    lbl(ax,4,5,'두 계열의 시간 차이가 달라 막대의 눈금은 각각의 최댓값에 맞췄다. 양쪽 정책의 실제 차이는 오른쪽 숫자로 비교한다.',11,muted)
    finish(fig,out,'policy_means')
def profiles(by,out):
    xs=(-8,-4,-2,0,2,4,8);ys=(1,2,4,8)
    cells={}
    for u in by:
        if u['block']=='E3' and u['supply']=='F1' and u['axis']=='gap_r' and u['contrast'] in ('G_1','G_plus','G_R'):
            g,r=map(int,u['value'].split('/'))
            cells[u['contrast'],r,g]=float(u['mean_gain'])
    check(len(cells)==84,'E3 cells')
    scale=max(abs(x) for x in cells.values()) or 1
    fig,axs=plt.subplots(3,1,figsize=(11.5,9.2));fig.subplots_adjust(left=.112,right=.96,bottom=.125,top=.832,hspace=.56)
    lbl(fig,.052,.942,'합성 회로에서 첫 교정과 반복 교정의 효과가 달라지는 조건',21)
    lbl(fig,.055,.887,'E3 · F1 · 평균 단축량 (step)      |      녹색은 단축, 주황색은 증가, 0은 평균 동률이다.',12,muted)
    cmap=LinearSegmentedColormap.from_list('benefit',[rust,'#f2f6f7',teal])
    for ax,met,head in zip(axs,('G_1','G_plus','G_R'),('기존 KCL → 일회형','일회형 → 반복형','기존 KCL → 반복형')):
        m=np.array([[cells[met,y,x] for x in xs]for y in ys])
        ax.imshow(m,cmap=cmap,vmin=-scale,vmax=scale,aspect='auto');ax.set_title(head,loc='left',fontproperties=fp,fontsize=13,color=ink)
        ax.set_xticks(range(7),xs);ax.set_yticks(range(4),ys)
        ax.set_xticks(np.arange(.5,6.5),minor=True);ax.set_yticks(np.arange(.5,3.5),minor=True)
        ax.grid(which='minor',color='white',lw=2)
        for (j,i),v in np.ndenumerate(m):
            ax.text(i,j,nice(v) if v else '0',ha='center',va='center',color='white' if abs(v)>.64*scale else ink,weight='bold',fontsize=11)
        ax.tick_params(which='both',length=0)
        for s in ax.spines.values():s.set_visible(False)
    lbl(fig,.036,.48,'머리 지지집합 반복 길이',13,muted,'center').set_rotation('vertical')
    lbl(fig,.53,.063,'초기 중심 사슬 길이 − 더 긴 잎의 길이',13,ink,'center')
    lbl(fig,.052,.024,'각 칸은 12개 머리 배치에서 얻은 평균이다. 초기 격차 +8은 12조건, 나머지는 두 잎의 역할을 바꿔 24조건이다.',11,muted)
    finish(fig,out,'e3_f1')
if __name__=='__main__':
    out=F/'figures';out.mkdir(exist_ok=True)
    gain_figure(rows(F/'summary.csv'),out)
    ranks(read(F/'primary.json'),out)
    profiles(rows(F/'by_group.csv'),out)
