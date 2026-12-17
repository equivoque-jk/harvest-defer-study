"""Plot G1 endpoint comparisons only, no predictive features."""
import numpy as np
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.font_manager import FontProperties
from pathlib import Path
from common_f import BASE,rows,read,check
G=BASE/'G';out=G/'figures'
ink='#113045';gray='#4a6478';teal='#00746a';orange='#b24a22';sky='#88adc4';pale='#e0e8ed';navy='#224d77'
font=FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
mpl.rcParams.update({'font.family':'DejaVu Sans','axes.unicode_minus':False,'text.color':ink,'xtick.color':gray,'ytick.color':gray,'pdf.fonttype':42})
def lab(ax,x,y,s,n=12,col=ink,align='left'):
    return ax.text(x,y,s,fontproperties=font,fontsize=n,color=col,ha=align,va='center')
def val(ax,x,y,s,sz=11,col=ink,weight='normal',align='center'):
    ax.text(x,y,s,ha=align,va='center',fontsize=sz,color=col,weight=weight)
def save(fig,k):
    fig.savefig(out/(k+'.png'),dpi=160);fig.savefig(out/(k+'.pdf'),metadata={'CreationDate':None});plt.close(fig)
def box():
    fig,ax=plt.subplots(figsize=(13.6,7.3));fig.subplots_adjust(left=.015,bottom=.025,right=.99,top=.98)
    ax.set(xlim=(0,100),ylim=(0,100));ax.axis('off')
    return fig,ax
def amount(x):return f'{float(x):+.3f}' if float(x)!=0 else '0.000'
def panels():
    data=rows(G/'summary.csv')
    return {(r['block'],r['family']):r for r in data if r['supply']=='F1' and r['block'] in ('D','NEW','BENCH')}
def first(g):
    fig,ax=box()
    lab(ax,3.2,93,'첫 중심 실행을 두 잎의 동시 실행으로 바꾼 결과',24)
    lab(ax,3.3,84.3,'벤치마크 F1    /    각 행은 40회로 × 두 배치다. 첫 번째 대상만 바꾼 뒤 두 실행 모두 KCL-P3를 따랐다.',13,gray)
    for x,co,name in [(4,teal,'두 잎 BC 승'),(21,sky,'실제 동률'),(36,orange,'중심 A 승'),(51,pale,'대상 없음')]:
        ax.add_patch(Rectangle((x,74.5),1.8,3,fc=co,ec='none'));lab(ax,x+2.6,76,name,11.5,gray)
    lab(ax,76.5,76,'BC / 동률 / A / 없음',11,gray,'center');lab(ax,91.5,76,'평균 단축',12,gray,'center')
    for j,(f,head)in enumerate((('qaoa','QAOA'),('harvest_random','Harvest random'))):
        y0=67-27*j;val(ax,3.5,y0,head,15,ink,'bold','left')
        for i,(b,k) in enumerate([('D','D'),('NEW','F NEW')]):
            y=y0-7-8.2*i;r=g[b,f];x=14
            val(ax,4,y,k,12,gray,'bold','left')
            seq=[int(r[name])for name in ('BC_wins','ties','A_wins','unexposed')]
            check(sum(seq)==80,'denominators')
            for h,co in zip(seq,[teal,sky,orange,pale]):
                w=52*h/80
                ax.add_patch(Rectangle((x,y-2.65),w,5.3,color=co,lw=0))
                if h>=6:val(ax,x+w/2,y,str(h),12,ink if co in (sky,pale)else 'white','bold')
                x+=w
            val(ax,76.5,y,' / '.join(map(str,seq)),11.3)
            v=float(r['mean_gain']);val(ax,91.5,y,amount(v),14,teal if v>0 else orange if v<0 else gray,'bold')
        ax.plot([3.5,96.5],[y0-21.5]*2,color=pale)
    lab(ax,3.5,11.7,'평균 단축량은 A 시간에서 BC 시간을 뺀 값이다. 양수면 두 잎을, 음수면 중심을 실행하는 편이 빠르다. 단위는 step이다.',11.6,gray)
    lab(ax,3.5,5.7,'대상 없음은 기준 경로에서 중심 하나만 남는 P3가 없던 조건이다. 전체 평균에는 0으로 반영하고 실제 동률과 구분했다.',11.6,gray)
    save(fig,'first_choice')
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
            val(ax,23+w,y+d,f'{t:.3f}',10.4,co,'bold','left')
        val(ax,77.4,y,r['best_fixed'],12,gray,'bold')
        val(ax,92,y,f"{float(r['oracle_all']):.3f}",14.8,ink,'bold')
        ax.plot([3,96],[y-6.5]*2,color=pale)
    lab(ax,3.4,11.8,'한 조건에서 최초로 중심을 실행할 한 순간만 바꾼다. 두 선택의 실제 완료 시간을 모두 아는 경우로 계산한 상한이다.',11.8,gray)
    lab(ax,3.4,5.5,'각 행은 대상이 없는 경우를 포함한 80조건이다. 실제 예측기의 성능 및 여러 번 적용한 결과는 측정하지 않았다.',11.8,gray)
    save(fig,'oracle')
def scatter():
    data=rows(G/'circuit_effects.csv')
    v=[r for r in data if r['supply']=='F1']
    scale=max(abs(int(r[x]))for r in v for x in ('compact','spaced')) or 1
    fig,axs=plt.subplots(1,2,figsize=(12.8,7.25));fig.subplots_adjust(left=.098,right=.958,top=.78,bottom=.20,wspace=.24)
    lab(fig,.047,.933,'같은 회로에서 배치를 바꾸면 선택의 우위가 유지되는가?',22)
    lab(fig,.05,.87,'두 축은 각각 중심 실행 시간에서 두 잎 실행 시간을 뺀 값이다. 원 안의 수는 같은 결과를 낸 회로 수다.',12,gray)
    for ax,(f,k) in zip(axs,[('qaoa','QAOA'),('harvest_random','Harvest random')]):
        from collections import Counter
        cs=Counter((int(r['compact']),int(r['spaced']))for r in v if r['family']==f)
        check(sum(cs.values())==80,'circuit count')
        ax.set_title(k+'   /   n = 80',loc='left',color=ink,fontsize=14,weight='bold',pad=10)
        for sp in ax.spines.values():sp.set_color(pale)
        ax.axhline(0,color='#94afc2',lw=1.1);ax.axvline(0,color='#94afc2',lw=1.1)
        ax.set_xlim(-scale-1,scale+1);ax.set_ylim(-scale-1,scale+1)
        ax.grid(color=pale,lw=.7);ax.set_axisbelow(True)
        for (x,y),n in cs.items():
            c=teal if min(x,y)>0 else orange if max(x,y)<0 else navy if x*y<0 else '#8199a9'
            ax.scatter(x,y,s=115+60*np.sqrt(n),color=c,lw=.4,edgecolor='white',zorder=2)
            if n>1:ax.text(x,y,str(n),color='white',fontsize=8.7,weight='bold',va='center',ha='center')
        ax.set_xlabel('compact (step)',fontsize=11)
    axs[0].set_ylabel('spaced (step)',fontsize=11)
    lab(fig,.05,.094,'녹색은 두 배치 모두 BC 승, 주황색은 두 배치 모두 A 승, 남색은 우위 역전, 회색은 하나 이상 차이가 0인 경우다.',11.2,gray)
    lab(fig,.05,.046,'D와 F NEW를 합친 160회로다. 숫자가 없는 점은 1회로이며, 개입할 기회가 없던 배치도 시간 차이를 0으로 뒀다.',11.2,gray)
    save(fig,'layout')
if __name__=='__main__':
    out.mkdir(exist_ok=True);g=panels();first(g);ceiling(g);scatter()
