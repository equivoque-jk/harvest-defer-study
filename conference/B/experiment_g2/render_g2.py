"""Publication figures from validated G2 tables, with no scheduler imports."""
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import Rectangle
import numpy as np
import math
from common_f import BASE,read,rows,check

G=BASE/'G2'; out=G/'figures'
ink='#123045'; slate='#496577'; teal='#00776D'; rust='#B44D24'
grid='#DAE4E9'; muted='#EBF1F4'; blue='#314E8D'
font=fm.FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
mpl.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'axes.unicode_minus':False})
def text(ax,x,y,s,size=12,color=ink,align='left',num=False,bold=False):
    fontargs={'fontweight':'bold' if bold else 'normal'} if num else {'fontproperties':font}
    return ax.text(x,y,str(s),ha=align,va='center',color=color,fontsize=size,**fontargs)
def begin(title,sub):
    fig=plt.figure(figsize=(13.0,7.5))
    ax=fig.add_axes([0,0,1,1])
    ax.axis('off');ax.set(xlim=(0,100),ylim=(0,100))
    text(ax,4,94,title,22)
    text(ax,4,87.2,sub,13,slate)
    ax.plot([4,96],[82.4]*2,color=grid,lw=1)
    return fig,ax
def finish(f,key):
    f.savefig(out/f'{key}.png',dpi=150)
    f.savefig(out/f'{key}.pdf',metadata={'CreationDate':None})
    plt.close(f)
def fmt(v):
    return f'{v:+.3f}' if abs(v)>=.0005 else '0.000'
def forest(title,sub,rr,key,note,head='단축량',compare=False):
    fig,ax=begin(title,sub)
    bundle=[(label,int(r['conditions']),*(float(r[k+ext])for ext in ('','_lo','_hi'))) for label,r,k in rr]
    low=min(0.,min(x[3]for x in bundle));hi=max(0.,max(x[4]for x in bundle))
    step=next(s for s in [.01,.02,.025,.05,.1,.2,.25,.4,.5,1,2,5,10] if s*6>=(hi-low))
    start=min(-step,math.floor(low/step)*step)
    stop=max(step,math.ceil(hi/step)*step)
    pos=lambda x:34+34*(x-start)/(stop-start)
    for x in np.arange(start,stop+step/3,step):
        z=pos(x)
        ax.plot([z,z],[17,73],c=slate if abs(x)<1e-7 else grid,lw=1.2 if abs(x)<1e-7 else .75,zorder=1)
        text(ax,z,13.4,f'{x:+.2f}' if abs(x)>.0001 else '0',9,slate,'center',True)
    for x,label,al in [(4,'비교 범위','left'),(28,'조건 수','center'),(51,head+'  (logical step)','center'),(76,'평균','center'),(89,'95% 구간','center')]:
        text(ax,x,78,label,12,slate,al)
    h=55/len(bundle)
    for j,(lab,n,v,l,r) in enumerate(bundle):
        y=72.5-h*(j+.5)
        if j%2==0:ax.add_patch(Rectangle((3.2,y-.48*h),93.6,.96*h,facecolor='#f5f8fa',ec='none',zorder=0))
        color=blue if compare else teal if v>=0 else rust
        text(ax,4,y,lab,12.5)
        text(ax,28,y,n,11,slate,'center',True)
        ax.plot([pos(l),pos(r)],[y,y],c=color,lw=2.35,solid_capstyle='round')
        ax.scatter(pos(v),y,c=color,s=60,edgecolors='white',lw=1,zorder=3)
        text(ax,76,y,fmt(v),12,color,'center',True,True)
        text(ax,89,y,f'[{fmt(l)}, {fmt(r)}]',10.4,ink,'center',True)
    text(ax,4,6,note,11.5,slate)
    finish(fig,key)

def profile():
    e=rows(G/'events.csv')
    m=(80,52)
    f,ax=begin('같은 회로에서 시점에 따라 달라지는 승자',
      '행은 QAOA 회로 80개, 열은 첫 번째 이후의 대상 순서다. 각 칸은 해당 사건에서만 선택을 바꾼 독립 실행이다.')
    for x,cap,col in [(4,'두 잎 BC 승',teal),(19,'동률','#CBD9E0'),(29,'중심 A 승',rust),(42,'해당 순번 없음','white')]:
        ax.add_patch(Rectangle((x,75.6),1.7,2.8,fc=col,ec=grid,lw=.6))
        text(ax,x+2.5,77,cap,11,slate)
    for i,layout in enumerate(['compact','spaced']):
        x0=10+45*i
        text(ax,x0,70.2,layout,13,ink,'left',True,True)
        z=np.full(m,np.nan)
        for r in e:
            if r['layout']!=layout:continue
            k=int(r['seed']);row=k-103200 if k<104000 else k-104000+40
            col=int(r['ordinal'])-2
            assert np.isnan(z[row,col])
            z[row,col]=np.sign(int(r['Y']))
        p=f.add_axes([x0/100,.17,.40,.50])
        p.imshow(z,cmap=mpl.colors.ListedColormap([rust,'#CBD9E0',teal]),interpolation='nearest',
                 vmin=-1,vmax=1,aspect='auto')
        p.set_yticks([])
        p.set_xticks([0,8,18,28,38,51],[2,10,20,30,40,53])
        p.tick_params(axis='both',colors=slate,labelsize=9,length=2)
        for a in p.spines.values():a.set_edgecolor(grid)
        for k in (19.5,39.5,59.5):p.axhline(k,c=ink if k==39.5 else slate,lw=.7)
    for i,name in enumerate(('D 32','NEW 32','D 40','NEW 40')):
        text(ax,9,60.75-i*12.5,name,10,slate,'right',True)
    text(ax,4,6,'두 배치의 행 순서는 동일하다. 각 구간은 seed 오름차순 20회로다. 색은 시간 차이의 부호만 나타낸다.',11.5,slate)
    finish(f,'events')

def render():
    check(read(G/'audit.json')['passed'],'audit required')
    out.mkdir(exist_ok=True)
    sm={r['scope']:r for r in rows(G/'summary.csv')+rows(G/'sensitivity.csv')}
    a=sm['ALL']
    forest('두 잎을 한 번 먼저 실행하면 얼마나 빨라질까?',
           'QAOA · F1    /    양수는 두 잎 BC가 빠르고 음수는 중심 A가 빠르다. 한 회로의 두 배치는 함께 재표집했다.',
           [('첫 대상 · G1',a,'first_Y'),('두 번째 대상',a,'second_Y'),('마지막 대상',a,'last_Y'),
            ('후속 전체 · G2',a,'mean_Y'),('D',sm['D'],'mean_Y'),('F NEW',sm['NEW'],'mean_Y'),
            ('32큐비트',sm['32'],'mean_Y'),('40큐비트',sm['40'],'mean_Y'),
            ('같은 두 잎 재등장 제외',sm['no_repeat'],'mean_Y')],
           'effects','조건마다 후속 사건의 평균을 먼저 구했다. 구간은 80회로를 표본·규모별로 10,000회 복원추출해 계산했다.')
    gx={(r['scope'],r['contrast']):r for r in rows(G/'by_gap.csv')+rows(G/'by_position.csv')}
    gap=gx['ALL','gap']
    rr=[('전체',gap),('D',gx['D','gap']),('F NEW',gx['NEW','gap']),
        ('앞부분',gx['ALL','gap_front']),('중간',gx['ALL','gap_middle']),('뒷부분',gx['ALL','gap_back']),
        ('재등장 제외',gx['no_repeat','gap'])]
    f,ax=begin('중심의 사슬 길이 우위에 따른 단축량',
               '같은 회로·배치에서 두 격차가 모두 관측된 조건끼리 비교했다.  g = 중심의 사슬 길이 - 두 잎 중 더 긴 사슬 길이')
    for x,label,al in [(4,'범위','left'),(20,'조건 수','center'),(49,'두 잎 선택의 평균 단축량  (step)','center'),(79,'g ≤ 2','center'),(91,'g ≥ 3','center')]:
        text(ax,x,77.5,label,12,slate,al)
    vals=[float(r[d+'_Y'+s])for k,r in rr for d in ('left','right')for s in ('_lo','_hi')]
    lo=min(-.05,*vals);hi=max(.05,*vals);span=hi-lo
    pos=lambda z:28+41*(z-lo)/span
    ax.plot([pos(0)]*2,[14,73],c=slate,lw=1)
    for j,(k,r) in enumerate(rr):
        y=68-j*8.2
        if j%2==0:ax.add_patch(Rectangle((3.2,y-4),93.6,8,fc='#f5f8fa',ec='none',zorder=0))
        text(ax,4,y,k,12.5)
        text(ax,20,y,r['conditions'],11,slate,'center',True)
        for d,pt,off,x,col in [('left','o',1.35,79,teal),('right','s',-1.35,91,blue)]:
            v,l,u=[float(r[d+'_Y'+s])for s in ('','_lo','_hi')]
            ax.plot([pos(l),pos(u)],[y+off]*2,lw=2,c=col)
            ax.scatter(pos(v),y+off,s=52,marker=pt,color=col,lw=.7,ec='white',zorder=3)
            text(ax,x,y,fmt(v),12,col,'center',True,True)
    text(ax,pos(0),12,'0',10,ink,'center',True)
    text(ax,4,5.5,'원은 작은 격차, 사각형은 큰 격차다. 가로선은 회로 재표집 95% 구간이다. 0선 오른쪽은 BC, 왼쪽은 A가 빠르다.',11.4,slate)
    finish(f,'criticality')
    cc=[]
    for k,n in [('four_cells','전체'),('matched_band','순서 구간 일치'),('min2','모든 칸 2건 이상'),('both_layouts','두 배치 모두 관측'),('no_repeat_four_cells','재등장 제외')]:
        for s,b in [('small','g ≤ 2'),('large','g ≥ 3')]:
            cc.append((n+'   ·   '+b,gx[k,'congestion_'+s+'_gap'],'diff'))
    forest('혼잡 셀이 많을 때 두 잎의 이득이 커지는가?',
           '양수일수록 혼잡 셀 3개 이상에서 두 잎의 상대적 이득이 크다. 같은 조건에서 두 혼잡 수준을 비교했다.',
           cc,'congestion','오차 막대는 회로 재표집 95% 구간이다. 순서 구간 일치는 같은 조건·길이 격차·후속 기회 구간까지 맞춘 대조다.',
           '3개 이상에서 2개를 뺀 차이',True)
    profile()
if __name__=='__main__':render()
