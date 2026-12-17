"""Plot aggregate and matched resource comparisons. Never interpolate across U and finite."""
from pathlib import Path
import json
from collections import Counter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
from supply_batch import ROOT,ORDER
from supply_tables import table
from verify_replay import check

OUT=ROOT/"figures"
INK="#142F43"; TEXT="#456076"; GRID="#DCE4EA"; PALE="#EFF4F7"
TEAL="#047768"; RUST="#AD4A28"; BLUE="#2E618F"
NAMES={"qft":"QFT","qaoa":"QAOA","harvest_random":"Harvest random",
       "cdkm_ripple_carry_adder":"CDKM adder","vqe_su2":"VQE-SU2","qnn":"QNN"}


def setup():
    OUT.mkdir(exist_ok=True)
    for path in ("/System/Library/Fonts/AppleSDGothicNeo.ttc","/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        if Path(path).exists():
            font_manager.fontManager.addfont(path)
            plt.rcParams["font.family"]=font_manager.FontProperties(fname=path).get_name()
            break
    plt.rcParams.update({"axes.unicode_minus":False,"font.size":12,"pdf.fonttype":42,
        "text.color":INK,"axes.labelcolor":TEXT,"xtick.color":TEXT,"ytick.color":TEXT,
        "axes.spines.top":False,"axes.spines.bottom":False,"axes.spines.left":False,"axes.spines.right":False})


def save(fig,name):
    fig.savefig(OUT/(name+".png"),dpi=155,facecolor="white")
    fig.savefig(OUT/(name+".pdf"),facecolor="white")
    plt.close(fig)


def overall():
    info=json.loads((ROOT/"summary.json").read_text())
    check(info["all_four_valid"]==528,"Use a common cohort for plotting")
    fig=plt.figure(figsize=(11.6,6.45));ax=fig.add_axes([.044,.14,.922,.633])
    ax.set(xlim=(0,100),ylim=(-.62,5.64));ax.axis("off")
    fig.text(.042,.919,"공급 간격에 따라 어느 정책이 먼저 끝났나",fontsize=21,weight="bold")
    fig.text(.044,.852,"같은 264개 입력 × 두 배치   |   각 행 528쌍   |   평균 개선율이 양수이면 Criticality가 더 짧다.",color=TEXT)
    for x,t,c in [(8.7,"정책별 우세와 동률",INK),(63.5,"Criticality",TEAL),(73.2,"동률",TEXT),(82.6,"Congestion",RUST),(95.2,"평균 개선율",INK)]:
        ax.text(x,5.32,t,color=c,ha="left" if x<10 else "center",weight="bold",va="center",fontsize=11.5)
    ax.plot([0,100],[4.97]*2,color=GRID,lw=.9)
    for r,y in zip(info["main"],[4.45,3.48,2.51,1.54,.04]):
        ax.text(.5,y,r["supply"],weight="bold",va="center",fontsize=15)
        x=8.7
        for k,text_pos,fc,fg in [("improved",63.5,TEAL,TEAL),("equal",73.2,GRID,TEXT),("worse",82.6,RUST,RUST)]:
            width=r[k]*47.6/r["valid"]
            ax.add_patch(Rectangle((x,y-.23),width,.46,facecolor=fc))
            ax.text(text_pos,y,f'{r[k]}',ha="center",va="center",color=fg,fontsize=13.5,weight="bold")
            x+=width
        val=r["mean_delta_pct"]
        ax.text(95.2,y,f"{val:+.3f}%",ha="center",va="center",fontsize=13.5,weight="bold")
    ax.plot([0,100],[.91,.91],color=TEXT,lw=.75,ls=(0,(4,3)))
    fig.text(.044,.057,"F1·F2·F3·F5는 동일한 세 포트의 재사용 간격을 바꿨다. U는 admission과 포트 예약 규칙이 다른 별도 대조군이다.",fontsize=11,color=TEXT)
    save(fig,"policy_outcomes")


def families():
    data={(r["family"],r["supply"]):r for r in table("by_group.csv") if r["axis"]=="family"}
    fig=plt.figure(figsize=(11.6,6.6));ax=fig.add_axes([.042,.134,.926,.664])
    ax.axis("off");ax.set(xlim=(0,100),ylim=(0,7.05))
    fig.text(.042,.921,"계열별로 본 Criticality의 평균 개선율",fontsize=21,weight="bold")
    fig.text(.043,.855,"양수는 Criticality 우세, 음수는 Congestion 우세를 뜻한다. 표본 수는 공급 조건 하나당 비교 쌍 수다.",color=TEXT,fontsize=12)
    xs=[32,46,60,74,93]
    for x,title in zip([0.3,21,*xs],["계열","쌍 수",*ORDER]):
        ax.text(x,6.57,title,ha="left" if x<1 else "center",weight="bold",va="center",fontsize=13)
    for i,f in enumerate(NAMES):
        y=5.53-i
        ax.text(.3,y,NAMES[f],va="center",weight="bold")
        ax.text(21,y,str(data[f,"F1"]["valid"]),ha="center",va="center")
        for x,s in zip(xs,ORDER):
            value=data[f,s]["mean_delta_pct"]
            fg=TEAL if value>0 else RUST if value<0 else TEXT
            ax.add_patch(Rectangle((x-6.65,y-.426),13.3,.85,fc=fg,alpha=.055+.2*min(1,abs(value)/3)))
            ax.text(x,y,f"{value:+.3f}%" if value else "0",ha="center",va="center",color=fg,weight="bold",fontsize=12.5)
    ax.axvline(83.6,color=TEXT,ls="--",lw=.85)
    fig.text(.043,.06,"각 계열 안에서 회로와 배치별 개선율을 평균했다. 오른쪽 U는 무제한 공급 조건이다.",color=TEXT,fontsize=11)
    save(fig,"by_family")


def events():
    data=table("cases/random12_201202_steps.csv")
    fig,axes=plt.subplots(2,1,figsize=(11.8,5.9))
    fig.subplots_adjust(left=.173,right=.962,bottom=.165,top=.736,hspace=.64)
    fig.text(.042,.91,"같은 연산을 언제 실행했나",fontsize=20,weight="bold")
    fig.text(.043,.834,"Harvest random 12큐비트  /  seed 201202  /  Compact       색이 있는 칸은 실제 실행한 연산 ID, 빈칸은 공급 대기다.",color=TEXT,fontsize=11.6)
    for ax,s in zip(axes,("F3","F5")):
        ax.set_xlim(-.05,33.25);ax.set_ylim(-.1,4.75)
        ax.set_yticks([])
        ax.set_xticks(range(0,33,2))
        ax.tick_params(length=0,labelsize=10)
        ax.text(-.145,1.07,s,transform=ax.transAxes,weight="bold",fontsize=15)
        for j,(p,color) in enumerate([("congestion",BLUE),("criticality",TEAL)]):
            y=(1-j)*2.45
            sub=[r for r in data if r["supply"]==s and r["policy"]==p]
            ax.add_patch(Rectangle((0,y),len(sub),2.07,fc=PALE))
            ax.text(-.145,y+1, p.title(),transform=ax.get_yaxis_transform(),va="center",color=color,weight="bold",fontsize=12)
            for r in sub:
                ids=json.loads(r["committed"])
                for h,op in enumerate(ids):
                    x=r["step"]
                    height=2.07/max(1,len(ids))
                    ax.add_patch(Rectangle((x+.02,y+h*height+.025),.96,height-.05,fc=color))
                    ax.text(x+.5,y+(h+.5)*height,str(op),ha="center",va="center",color="white",fontsize=8.8,weight="bold")
            ax.axvline(len(sub),ymin=(y+.1)/4.85,ymax=(y+2.17)/4.85,color=color,lw=1)
    fig.text(.043,.046,"가로축은 0부터 센 step이다. 같은 열에 두 연산이 쌓이면 두 포트를 동시에 소비했다.",color=TEXT,fontsize=11)
    save(fig,"f3_f5_case")


if __name__=="__main__":
    setup()
    overall()
    families()
    events()
