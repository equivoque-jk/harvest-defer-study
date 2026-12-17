"""Primary paired contrasts in Korean. The displayed means include both layouts of all 40 seeds."""
import argparse, csv, statistics
from collections import Counter
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle

def render(root):
    data=list(csv.DictReader((root/'makespans.csv').open()))
    if len(data)!=320 or any(row['valid_policies']!='10' for row in data):
        raise ValueError('Primary figure requires all locked D cells')
    output=root/'figures'
    output.mkdir(exist_ok=True)
    font=FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
    fig=plt.figure(figsize=(13,7.7),facecolor='white')
    ink='#102f43';muted='#526879';green='#05735f';orange='#aa4227'
    def text(x,y,t,size=13,color=ink,align='left',kor=False,bold=False):
        style={'fontproperties':font} if kor else {'family':'DejaVu Sans'}
        return fig.text(x,y,t,fontsize=size,color=color,ha=align,va='center',
            fontweight='bold' if bold else 'normal',**style)
    def rect(x,y,w,h,c):
        fig.add_artist(Rectangle((x,y),w,h,facecolor=c,edgecolor='none',
                                 transform=fig.transFigure,zorder=0))
    text(.054,.923,'경로 크기(L)에 후속 사슬 길이(K) 또는 혼잡 셀 수(C)를 추가한 효과',24,kor=True)
    text(.055,.858,'같은 회로·배치·공급에서 비교했다.   평균 단축량이 양수이면 기준을 추가했을 때 회로가 더 빨리 끝났다.',14,muted,kor=True)
    x0=.359;w=.304
    for x,title,align in [(.055,'공급','left'),(.131,'회로','left'),(.280,'추가','left'),
                          (x0+w/2,'80조건의 결과 분포','center'),(.786,'개선 / 동률 / 악화','center'),(.944,'평균 단축 (step)','right')]:
        text(x,.777,title,12,muted,align,True)
    colors=[green,'#d5dfe4',orange]
    for i,(s,f) in enumerate([('F1','qaoa'),('F1','harvest_random'),('F2','qaoa'),('F2','harvest_random')]):
        rows=[r for r in data if r['supply']==s and r['family']==f]
        if len(rows)!=80 or set(Counter(r['instance'] for r in rows).values())!={2}:
            raise ValueError('Unpaired inputs')
        y=.696-i*.144
        rect(.051,y+.046,.898,.0019,ink if i in [0,2] else '#c4d3db')
        text(.055,y-.032,s,14,ink,bold=True)
        text(.131,y-.032,'QAOA' if f=='qaoa' else 'Harvest random',12.2)
        for j,policy in enumerate(['KL','CL']):
            d=[int(r['L'])-int(r[policy]) for r in rows]
            n=[sum(v>0 for v in d),d.count(0),sum(v<0 for v in d)]
            value=statistics.mean(d)
            cy=y-.064*j
            text(.286,cy,policy[0],14,bold=True)
            left=x0
            for v,color in zip(n,colors):
                wid=w*v/len(rows)
                if v:rect(left,cy-.014,wid,.028,color)
                left+=wid
            text(.786,cy,'  /  '.join(map(str,n)),12,ink,'center')
            text(.944,cy,f'{value:+.4f}' if value else '0.0000',13.4,green if value>0 else orange if value<0 else muted,'right',bold=True)
    rect(.051,.153,.898,.0019,ink)
    for i,(title,color) in enumerate(zip(['개선','동률','악화'],colors)):
        rect(.055+i*.065,.097,.012,.017,color)
        text(.073+i*.065,.105,title,11,muted,kor=True)
    text(.310,.105,'K는 L → KL, C는 L → CL이다.   각 행은 32·40큐비트 회로 40개에 배치 두 가지를 적용한 값이다.',12,muted,kor=True)
    text(.055,.047,'QUICK    /    Harvest    /    D1',9.5,muted,bold=True)
    text(.944,.047,'Source    makespans.csv     ·     320 paired conditions',9.5,muted,'right')
    fig.savefig(output/'primary_ko.png',dpi=160,facecolor='white')
    plt.close(fig)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,default=Path('results/followup/D'))
    render(ap.parse_args().root)
