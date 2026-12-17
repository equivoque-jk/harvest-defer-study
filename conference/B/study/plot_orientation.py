"""Figures for paired orientation results, with separate families and supply modes."""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt,font_manager
from matplotlib.patches import Rectangle,Patch
from orientation_batch import ROOT,ORDER,WIDTHS
from orientation_tables import rows

NAVY="#18394F"; MUTED="#4E6678"; TEAL="#087966"; RUST="#A1492D"; LIGHT="#E7EDF1"
CATS=("reversal","emerged","disappeared","both_tied","retained")
COLORS=("#674D9C","#008975","#CF8953","#DCE4E8","#5B7892")
NAMES=("엄격한 역전","동률→차이","차이→동률","양쪽 동률","우세 유지")


def configure():
    dest=ROOT/"figures";dest.mkdir(exist_ok=True)
    for f in ("/System/Library/Fonts/AppleSDGothicNeo.ttc","/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        if Path(f).exists():
            font_manager.fontManager.addfont(f);plt.rcParams["font.family"]=font_manager.FontProperties(fname=f).get_name();break
    plt.rcParams.update({"font.size":11.5,"text.color":NAVY,"axes.unicode_minus":False,"pdf.fonttype":42,
                         "axes.labelcolor":MUTED,"ytick.color":MUTED,"xtick.color":MUTED})


def save(fig,name):
    for ext in ("png","pdf"):fig.savefig(ROOT/"figures"/(name+"."+ext),dpi=150,facecolor="white")
    plt.close(fig)


def classes():
    src={(v["supply"],v["family"]):v for v in rows("by_group.csv") if v["axis"]=="family"}
    fig=plt.figure(figsize=(11.8,6.4));ax=fig.add_axes([.045,.16,.91,.60]);ax.axis("off");ax.set(xlim=(0,106),ylim=(-.85,6.1))
    fig.text(.045,.924,"배치 방향을 바꿨을 때의 정책 우열",weight="bold",fontsize=21)
    fig.text(.045,.862,"막대 길이는 계열 안에서의 비율이다. 오른쪽에는 엄격한 역전의 개수와 두 가지 분모를 표시했다.",color=MUTED)
    ax.text(13.8,5.81,"전체 유효 조건",color=MUTED)
    ax.text(81.5,5.81,"역전 / 전체",ha="center",weight="bold")
    ax.text(100,5.81,"역전 / 양쪽 비동률",ha="center",weight="bold",fontsize=10.5)
    for j,s in enumerate(ORDER):
        for i,f in enumerate(("qft","qaoa")):
            y=5-j*2.12-i*.83
            t=src[s,f];total=t["valid"];lo=15
            if not i:ax.text(.3,y,s,weight="bold",va="center",fontsize=15)
            ax.text(6.3,y,f.upper(),va="center",color=MUTED)
            for cat,col in zip(CATS,COLORS):
                w=52*t[cat]/total if total else 0
                ax.add_patch(Rectangle((lo,y-.22),w,.44,facecolor=col));lo+=w
            ax.text(81.5,y,f'{t["reversal"]} / {total}',ha="center",va="center")
            b=t["both_nontie"];den=f'{t["reversal"]} / {b}' if b else "해당 없음"
            ax.text(100,y,den,ha="center",va="center",color=MUTED)
        ax.plot([0,106],[y-.57,y-.57],lw=.55,color=LIGHT)
    fig.legend(handles=[Patch(fc=c,label=t) for c,t in zip(COLORS,NAMES)],loc="lower left",bbox_to_anchor=(.035,.039),
               frameon=False,ncol=5,handlelength=1.1,columnspacing=2.6)
    save(fig,"orientation_classes")


def qft():
    g={(r["layout"],r["width"],r["supply"]):r for r in rows("qft_grid.csv")}
    fig=plt.figure(figsize=(11.5,6.4));ax=fig.add_axes([.04,.139,.926,.645]);ax.set_xlim(-.08,6.16);ax.set_ylim(-.15,7.1);ax.axis("off")
    fig.text(.042,.92,"QFT의 정책 격차는 어느 방향으로 변했나",fontsize=20.5,weight="bold")
    fig.text(.044,.85,"각 칸은 원래 방향 O → 전치 방향 T의 격차 D다. 양수이면 Criticality가 해당 step 수만큼 짧다.",color=MUTED)
    for j,w in enumerate(WIDTHS):ax.text(1.44+j,6.71,f"{w}q",ha="center",weight="bold")
    for j,s in enumerate(ORDER):
        for i,l in enumerate(("compact","spaced")):
            y=5.72-j*2.04-.86*i
            if i==0:ax.text(0,y,s,va="center",weight="bold",fontsize=14)
            ax.text(.28,y,l.capitalize(),va="center",color=MUTED,fontsize=10)
            for h,w in enumerate(WIDTHS):
                r=g[l,w,s];a,b=r["D_O"],r["D_T"]
                fc="#EBE4F6" if r["strict_reversal"] else LIGHT if a==b==0 else "#EEF4F4"
                ax.add_patch(Rectangle((.97+h,y-.35),.95,.70,fc=fc))
                fmt=lambda v: f"{v:+d}" if v else "0"
                ax.text(1.44+h,y,fmt(a)+" → "+fmt(b),ha="center",va="center",
                        weight="bold" if r["strict_reversal"] else "normal",color="#533588" if r["strict_reversal"] else NAVY)
    fig.text(.044,.065,"보라색은 엄격한 우열 역전이다. 16큐비트 4×4는 원래와 전치가 동일해 분석에서 제외했다.",color=MUTED)
    save(fig,"qft_policy_gaps")


def qaoa():
    data=rows("qaoa_seeds.csv")
    fig,axs=plt.subplots(1,2,figsize=(12.5,6.1),sharey=True)
    fig.subplots_adjust(left=.085,right=.975,top=.758,bottom=.19,wspace=.075)
    fig.text(.045,.926,"QAOA 20개 seed에서 본 배치 전후 격차 변화",fontsize=20.5,weight="bold")
    fig.text(.045,.858,"점 하나는 같은 입력과 배치의 D(T) - D(O)다. 값이 클수록 전치 후 Criticality 쪽으로 격차가 이동한다.",color=MUTED)
    for ax,s in zip(axs,("U","F1")):
        ax.set_title("무제한 공급 U" if s=="U" else "유한 공급 F1",loc="left",color=NAVY,weight="bold",pad=10)
        ax.axhline(0,color="#516874",lw=1);ax.set_axisbelow(True);ax.grid(axis="y",color=LIGHT,lw=.7)
        for h,w in enumerate(WIDTHS):
            for l,dx,color in (("compact",-.18,TEAL),("spaced",.18,RUST)):
                rr=sorted((x for x in data if x["supply"]==s and x["width"]==w and x["layout"]==l),key=lambda x:x["seed"])
                vals=[x["gap_change"] for x in rr if x["valid"]]
                x=h+dx;offset=np.linspace(-.091,.091,len(vals))
                ax.scatter(x+offset,vals,c=color,s=15,alpha=.54,linewidth=0)
                if vals:ax.plot([x-.10,x+.10],[np.median(vals)]*2,color=color,lw=2.8)
        ax.set_xticks(range(5),[f"{w}q" for w in WIDTHS]);ax.tick_params(length=0)
        for spine in ("top","bottom","left","right"):ax.spines[spine].set_visible(False)
    axs[0].set_ylabel("격차 변화 (logical step)")
    fig.legend(handles=[Patch(fc=TEAL,label="Compact"),Patch(fc=RUST,label="Spaced")],loc="lower left",bbox_to_anchor=(.048,.041),
               frameon=False,ncol=2)
    f5=[x['gap_change'] for x in data if x["supply"]=='F5' and x["valid"]]
    fig.text(.34,.074,f"가로 선은 20개 seed의 중앙값이다. F5의 격차 변화 범위는 {min(f5)}~{max(f5)} step이었다.",color=MUTED,fontsize=10.5)
    save(fig,"qaoa_seed_shifts")

if __name__=="__main__":
    configure();classes();qft();qaoa()
