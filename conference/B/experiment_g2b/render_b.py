"""Post-audit graphics only. All scores and selection keys come from the locked pipeline."""
from pathlib import Path
from collections import Counter
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.font_manager import FontProperties
import numpy as np
from common_f import BASE, read, rows, check, save, table, rawrow
B=BASE/'G2b'
OUT=B/'figures'
font=FontProperties(fname='/System/Library/Fonts/AppleSDGothicNeo.ttc')
mpl.rcParams.update({'font.family':'DejaVu Sans','axes.unicode_minus':False,'pdf.fonttype':42})
ink='#142E42';blue='#285798';teal='#067568';orange='#B24B22';gray='#526B7C';grid='#D4E3E7';tint='#F2F7F9'
def tx(a,x,y,s,sz=12,c=ink,align='left',num=False):
    a.text(x,y,s,ha=align,va='center',fontsize=sz,color=c,**({}if num else {'fontproperties':font}))
def canvas(title,caption):
    f=plt.figure(figsize=(14,8))
    a=f.add_axes((0,0,1,1));a.axis('off');a.set(xlim=(0,100),ylim=(0,100))
    tx(a,3.6,94,title,23);tx(a,3.7,87.4,caption,13,gray)
    a.plot([3.6,96.4],[83,83],color=grid,lw=1.2)
    return f,a
def finish(f,name):
    for fmt in ['png','pdf']:
        f.savefig(OUT/(name+'.'+fmt),dpi=145,metadata={'CreationDate':None} if fmt=='pdf' else None)
    plt.close(f)
def fmt(x):return f'{x:+.4f}' if abs(x)>=.00005 else '0.0000'
def forest(name,title,caption,note,rr,lab):
    f,a=canvas(title,caption)
    tr=[(s,*(float(row[field+ext]) for ext in ('','_lo','_hi')),color) for s,row,field,color in rr]
    lo=min(0,min(r[2] for r in tr));hi=max(.01,max(r[3]for r in tr))
    st=next(z for z in (.005,.01,.02,.025,.05,.1,.2,.25,.3,.4,.5,1,2) if z*6>=hi-lo)
    lo=st*min(-1,np.floor(lo/st));hi=st*max(1,np.ceil(hi/st))
    pos=lambda x:30+38*(x-lo)/(hi-lo)
    for i in np.arange(lo,hi+st/2,st):
        a.plot([pos(i)]*2,[16,73],color=gray if abs(i)<.0001 else grid,lw=1.15 if abs(i)<.0001 else .7,zorder=1)
        tx(a,pos(i),12.5,'0'if abs(i)<.0001 else f'{i:+.2f}',9,gray,'center',True)
    for x,n,al in [(3.6,'선택 방식 · 비교 범위','left'),(49,lab+' (step)','center'),(76,'평균','center'),(89,'95% 구간','center')]:
        tx(a,x,78,n,12.3,gray,al)
    gap=56/len(tr)
    for j,(s,v,l,h,c) in enumerate(tr):
        y=72.5-gap*(j+.5)
        if j%2==0:a.add_patch(Rectangle((3,y-gap*.49),94,gap*.98,fc=tint,ec='none',zorder=0))
        tx(a,3.6,y,s,12.1,c)
        a.plot([pos(l),pos(h)],[y,y],lw=2.5,c=c,solid_capstyle='round')
        a.scatter(pos(v),y,c=c,s=63,edgecolors='white',lw=1,zorder=3)
        tx(a,76,y,fmt(v),12,c,'center',True)
        tx(a,89,y,f'[{fmt(l)}, {fmt(h)}]',9.6,ink,'center',True)
    tx(a,3.6,5.5,note,11.5,gray)
    finish(f,name)
def values():
    v={(r['scope'],r['model']):r for r in rows(B/'policy_value.csv')}
    keys=[('g0','사슬 길이 동률'),('g2','길이 차이 2 이하'),('s','두 step 완료 수'),('M0','현재 정보'),('MN','DAG 활성화 추가'),
          ('MNA','DAG와 후보 수 추가'),('MS','실행 가능량 추가'),('MR','후속 경합 추가'),('MSNR','전체 모형  S + N + R'),('MEXT','전체와 초기 경합 추가')]
    forest('policy','고정 BC보다 완주 시간을 더 줄일 수 있는가?',
      'F NEW 40회로 · 80조건 · 1,916건    /    오른쪽은 두 잎을 고정 선택할 때보다 빠르고 왼쪽은 느리다.',
      '각 점은 조건별 평균을 같은 가중치로 합친 값이다. 모형은 D에서 고정하고 평가 회로를 10,000회 재표집했다.',
      [(k,v['NEW',n],'delta_BC',teal if n=='MSNR' else blue if n in ('MNA','MEXT') else gray) for n,k in keys],'고정 BC 대비 추가 단축')
    ab={(r['left'],r['right']):r for r in rows(B/'ablation.csv') if r['scope']=='NEW'}
    groups=[('S  단독 추가','MS','M0'),('S  나머지 두 정보에 추가','MSNR','MNR'),
           ('N  단독 추가','MN','M0'),('N  나머지 두 정보에 추가','MSNR','MSR'),
           ('R  단독 추가','MR','M0'),('R  나머지 두 정보에 추가','MSNR','MSN'),
           ('전체  vs  현재 정보','MSNR','M0'),('전체  vs  DAG','MSNR','MN'),
           ('전체  vs  DAG와 후보 수','MSNR','MNA'),('초기 경합 추가  vs  전체','MEXT','MSNR')]
    forest('increment','어떤 정보가 선택에 도움이 되었는가?',
         'S   후속 실행 가능량       N   DAG 활성화       R   재배선 이후 남은 경합       /       양수이면 정보를 추가한 쪽이 유리하다.',
         'F NEW의 같은 회로에서 두 방식의 시간 차이를 먼저 계산했다. 각 값은 독립적인 물리적 인과 효과로 해석할 수 없다.',
         [(k,ab[l,r],'diff',[blue,teal,orange][j//2] if j<6 else ink)for j,(k,l,r) in enumerate(groups)],'짝지은 시간 차이')
def line(v):return ', '.join(str(k) for k in v) if v else '없음'
def diagram(a,routes,layout,order):
    w,h=layout['width'],layout['height']
    a.set(xlim=(-.7,w-.3),ylim=(h-.3,-.7));a.set_aspect('equal');a.axis('off')
    for tile in layout['mapping']:
        for x,y in tile:a.add_patch(Rectangle((x-.43,y-.43),.86,.86,fc='#E4ECF0',ec='#CBD9DF',lw=.35))
    used=Counter()
    for k,row in enumerate(routes):
        op=row['operation'];c=order[op]
        xy=[tuple(x) for x in row['route_cells']]
        used.update(xy)
        if xy:a.scatter(*zip(*xy),s=8,c=c,zorder=3)
        for u,v in row['edges']:
            if isinstance(u,list)and isinstance(v,list):
                a.plot([u[0],v[0]],[u[1],v[1]],color=c,lw=2,zorder=2,solid_capstyle='round')
            elif isinstance(u,list) or isinstance(v,list):
                x,y=u if isinstance(u,list) else v
                a.scatter(x,y,s=22,facecolors='white',edgecolors=c,lw=1.3,zorder=4)
    for xy,n in used.items():
        if n>1:a.scatter(*xy,s=75,marker='s',c='#F5BD39',edgecolors='#985213',lw=.8,zorder=5)
def example(key,r,z):
    ev=next(p for p in z['previews'] if p['event_id']==r['event_id'])
    before=next(x for x in z['g']['first']if x['idx']==ev['idx'])
    branches=ev['arms'];layout=z['identity']['layout_details']
    f,a=canvas(f"같은 상태에서 비교한 다음 한 step     /     {r['seed']} · {r['layout']}",
          f"대상 순번 {r['ordinal']}    |    선택 시각 {r['step']}    |    실제 완주 시간 A {r['T_A']}  ·  BC {r['T_BC']}    |    두 잎 선택 시 단축량 {int(r['Y']):+d} step")
    route_sets=[before['routes'],branches['A']['active'],branches['BC']['active']]
    for j,(name,routes) in enumerate(zip(['현재  t','A 선택 후  t+1','BC 선택 후  t+1'],route_sets)):
        x=3.5+j*31.6
        tx(a,x,78,name,15)
        rank=([ev['center']]+ev['leaves']) if j==0 else [row['operation'] for row in routes]
        colors={op:c for op,c in zip(rank,[orange,teal,blue])}
        sub=f.add_axes([x/100,.455,.294,.285])
        diagram(sub,routes,layout,colors)
        for k,op in enumerate(rank):
            a.add_patch(Rectangle((x+k*9.5,41.6),1,1.7,fc=colors[op],ec='none'))
            tx(a,x+k*9.5+1.4,42.45,str(op),10.7,colors[op],num=True)
        if j==0:
            body=[('중심',str(ev['center'])),('두 잎',line(ev['leaves'])),('사슬 격차',r['g']),('혼잡 셀 수',r['cA']),('전체 모형 선택','BC' if int(r['I_left']) else 'A')]
        else:
            arm='A' if j==1 else 'BC'
            b=branches[arm]
            body=[('새로 준비',line(b['opened'])),('입장',line(b['admission']['admitted'])),
                  ('혼잡 셀 수',r['o_'+arm]),('미룸',line([d['chosen'] for d in b['decisions']])),
                  ('확정',line([v['operation']for v in b['schedule']]))]
        for t,(head,v) in enumerate(body):
            y=36-t*5.4
            tx(a,x,y,head,11.6,gray)
            tx(a,x+10.7,y,str(v).removesuffix('.0'),10.6,ink)
    tx(a,3.6,5.5,'배선의 색은 각 그림 아래의 연산 ID와 대응한다. 노란 사각형은 첫 drop 전 공유 셀, 빈 원은 terminal에 닿는 라우팅 셀이다.',11.4,gray)
    finish(f,key)
    save(B/'cases'/(key+'.json'),dict(selection=r,current=before,preview=ev,layout=layout))
def main():
    check(read(B/'audit.json')['passed'],'audit')
    OUT.mkdir(exist_ok=True);(B/'cases').mkdir(exist_ok=True)
    values()
    index={r['pair_id']:r for r in rows(B/'main/runs.csv')if r['mode']=='AB'}
    for r in rows(B/'selected_cases.csv'):
        if int(r['observed']):example(r['right']+'_'+r['kind'],r,rawrow(index[r['pair_id']]))
if __name__=='__main__':main()
