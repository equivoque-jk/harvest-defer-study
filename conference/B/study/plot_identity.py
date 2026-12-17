"""Figures for A. Use only verified comparisons and source-ID timelines."""
from pathlib import Path
from collections import Counter
import argparse
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager
from matplotlib.patches import Rectangle, Patch
from identity_tables import load_csv
from identity_batch import ROOT

DEST=ROOT/"figures"
INK="#152F45"
MUTED="#466478"
TEAL="#06776F"
BLUE="#2E628E"
RUST="#A64F2A"
ORANGE="#F1A43C"
BG="#EDF2F5"
LIGHT="#D9E2E9"
NAMES={"vqe_su2":"VQE-SU2","qnn":"QNN"}
LAYOUTS=("compact","spaced")
FAMILY=("vqe_su2","qnn")
WIDTHS=(12,16,20,24,32,40)


def setup():
    DEST.mkdir(exist_ok=True)
    for f in (Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
              Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")):
        if f.exists():
            font_manager.fontManager.addfont(str(f))
            plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(f)).get_name()
            break
    plt.rcParams.update({"axes.unicode_minus":False,"font.size":12,"text.color":INK,
                         "axes.labelcolor":MUTED,"xtick.color":MUTED,"ytick.color":INK,
                         "axes.spines.top":False,"axes.spines.right":False,"axes.spines.left":False,
                         "axes.spines.bottom":False,"axes.titlesize":15,"pdf.fonttype":42})


def save(fig,name):
    fig.savefig(DEST/(name+".png"),facecolor="white",dpi=165)
    fig.savefig(DEST/(name+".pdf"),facecolor="white")
    plt.close(fig)


def timeline():
    fig,axs=plt.subplots(2,1,figsize=(12.1,7.3))
    fig.subplots_adjust(left=.194,right=.92,bottom=.116,top=.796,hspace=.62)
    fig.text(.042,.937,"항등회전 제거 전후의 실제 실행 시간표",fontsize=21,weight="bold")
    fig.text(.043,.878,"12큐비트  /  Compact  /  무제한 공급       한 칸은 연산 1개이며 같은 열의 연산은 동시에 실행됐다.",fontsize=12,color=MUTED)
    fig.legend(handles=[Patch(color=BLUE,label="Congestion"),Patch(color=TEAL,label="Criticality"),
                        Patch(color=ORANGE,label="제거 대상인 0 회전")],ncol=3,frameon=False,
               loc="upper right",bbox_to_anchor=(.965,.855),fontsize=11,handlelength=1.2)
    for ax,fam in zip(axs,FAMILY):
        rows=load_csv(ROOT/"cases"/(fam+"-12-compact-unlimited")/"timeline.csv")
        L=max(x["step"] for x in rows)+1
        ax.set_xlim(0,L*1.045)
        ax.set_ylim(-.15,4.42)
        ax.text(-.18,1.082,NAMES[fam],transform=ax.transAxes,fontsize=16,weight="bold")
        tick=20 if L>100 else 10
        ax.set_xticks(list(range(0,L+1,tick)))
        ax.set_yticks([])
        ax.tick_params(length=0,pad=5,labelsize=10)
        ax.grid(axis="x",color=LIGHT,ls=":",lw=.9,zorder=0)
        for idx,(stage,pol) in enumerate([("a0","congestion"),("a0","criticality"),("a1","congestion"),("a1","criticality")]):
            y=3-idx+(.32 if idx<2 else 0)
            color=BLUE if pol=="congestion" else TEAL
            e=[r for r in rows if r["stage"]==stage and r["policy"]==pol]
            n=max(r["step"] for r in e)+1
            ax.add_patch(Rectangle((0,y),n,.75,facecolor=BG,zorder=1))
            counter=Counter(r["step"] for r in e)
            h=.75/max(counter.values())
            assert max(counter.values())==3
            occ=Counter()
            for r in e:
                t=r["step"]
                ax.add_patch(Rectangle((t,y+occ[t]*h),1,h,fc=ORANGE if r["removed"] else color,
                             ec="white",lw=.15,zorder=2))
                occ[t]+=1
            ax.text(-.18,y+.32,stage.upper(),color=MUTED,transform=ax.get_yaxis_transform(),va="center",fontsize=11)
            ax.text(-.139,y+.32,pol.title(),color=color,transform=ax.get_yaxis_transform(),va="center",fontsize=11.5)
            ax.text(n+.012*L,y+.32,str(n),color=color,va="center",weight="bold",fontsize=12)
        ax.axhline(2.03,color=LIGHT,linewidth=.8,zorder=0)
    fig.text(.042,.031,"A0는 원본, A1은 0 회전을 제거한 입력이다. 행 끝 숫자는 전체 소요 step 수이며 가로축은 경과한 step 수다.",color=MUTED,fontsize=11)
    save(fig,"timelines_12q")


def gap_matrix():
    rows=[r for r in load_csv(ROOT/"changed_pairs.csv") if r["supply"]=="U" and r["valid"]]
    lookup={(r["family"],r["layout"],r["width"]):r for r in rows}
    fig,ax=plt.subplots(figsize=(11.6,6.35))
    fig.subplots_adjust(left=.21,right=.95,bottom=.16,top=.78)
    fig.text(.042,.93,"무제한 공급에서 두 정책의 격차는 어떻게 바뀌었나",fontsize=20,weight="bold")
    fig.text(.043,.862,"각 칸은 Congestion의 소요 시간에서 Criticality의 소요 시간을 뺀 값이다. 단위는 step이다.",fontsize=12,color=MUTED)
    labels=[(fam,layout,s) for fam in FAMILY for layout in LAYOUTS for s in ("a0","a1")]
    ax.set_xlim(0,6)
    ax.set_ylim(0,8.6)
    ax.axis("off")
    for j,w in enumerate(WIDTHS):
        ax.text(j+.5,8.43,f"{w}q",ha="center",va="center",weight="bold")
    for i,(fam,layout,s) in enumerate(labels):
        y=7-i
        if i%2==0:
            ax.text(-1.32,y+.47,NAMES[fam],va="center",weight="bold",fontsize=12)
            ax.text(-1.32,y-.46,layout.capitalize(),va="center",color=MUTED,fontsize=11)
        ax.text(-.15,y+.51,s.upper(),ha="right",va="center",color=MUTED,fontsize=11)
        for j,w in enumerate(WIDTHS):
            r=lookup.get((fam,layout,w))
            d=r[s+"_delta_steps"] if r else None
            color="#FFFFFF" if d is None else ("#D5EDE7" if d>0 else "#F7DFD3" if d<0 else BG)
            fg=INK if not d else TEAL if d>0 else RUST
            label="—" if d is None else f"{d:+d}" if d else "0"
            ax.add_patch(Rectangle((j+.022,y+.045+(0 if not i%2 else .095)),.956,.842,
                                   facecolor=color,edgecolor="none"))
            ax.text(j+.5,y+.47+(0 if not i%2 else .095),label,color=fg,ha="center",va="center",
                    fontsize=15,weight="bold")
    fig.text(.043,.094,"A0  제거 전       A1  제거 후",color=MUTED,fontsize=12)
    fig.text(.365,.094,"양수   Criticality 단축",color=TEAL,weight="bold")
    fig.text(.598,.094,"0   두 정책 동률",color=MUTED,weight="bold")
    fig.text(.785,.094,"음수   Congestion 단축",color=RUST,weight="bold")
    fig.text(.043,.037,"변경된 12개 입력의 두 배치를 모두 표시했다. 제한 공급 결과는 본문과 비교표에서 별도로 제시한다.",color=MUTED,fontsize=10.7)
    save(fig,"gap_matrix")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--timeline-only",action="store_true")
    setup()
    timeline()
    if not p.parse_args().timeline_only:
        gap_matrix()
