"""Circuit-grouped, training-only MSNR fits for G2c. No file access."""
from collections import Counter, defaultdict
from itertools import combinations
import math
import numpy as np

COLS = ("g kA dk cA dc lenA lenBC ready n_A n_BC s_pos "
        "a_A j_A h_A a_BC j_BC h_BC e_A o_A f_A q_A e_BC o_BC f_BC q_BC").split()
TAUS = ("0", "0.25", "0.5", "1", "2", "inf")
JS = ("J0","J025","J05","J1","J2","Jinf")
EPS = 1e-12
SIZES = (354, 344, 393, 355, 373)
META = "pair_id event_id instance layout seed width ordinal step".split()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key(r):
    return r['pair_id'], r['event_id']


def unique(rows):
    index = {key(r): r for r in rows}
    require(len(rows) == len(index), 'duplicate event')
    return index


def sample(rows, block):
    require(len(unique(rows)) == (1819 if block == 'D' else 1916), 'input size')
    instances, pairs, order = defaultdict(set), defaultdict(set), defaultdict(list)
    seed_width = defaultdict(set)
    for r in rows:
        require(r['block']==block, 'wrong cohort')
        for k in ('seed','width','ordinal','step'):
            r[k] = int(r[k])
        for k in COLS:
            r[k] = float(r[k])
            require(math.isfinite(r[k]), 'non-finite input')
        s = 1 + r['n_BC'] - r['n_A']
        require(s == int(s) and r['s_pos'] == int(s > 0), 'progress')
        r['s'] = int(s)
        seed_width[r['width']].add(r['seed'])
        instances[r['instance']].add((r['width'], r['seed']))
        pairs[(r['instance'],r['layout'])].add(r['pair_id'])
        order[r['pair_id']].append(r['ordinal'])
    require(len(instances)==40 and all(len(v)==1 for v in instances.values()), 'instances')
    require(len(order)==80 and len(pairs)==80 and
            all(len(pairs[i,l])==1 for i in instances for l in ('compact','spaced')), 'paired layouts')
    require(all(sorted(o)==list(range(2,2+len(o))) for o in order.values()), 'ordinals')
    offset = 0 if block=='D' else 20
    seeds = {w: set(range(a+offset, a+offset+20)) for w,a in ((32,103200),(40,104000))}
    require(seed_width==seeds, 'cohort seeds')
    for r in rows:
        r['fold'] = sorted(seeds[r['width']]).index(r['seed'])%5 if block=='D' else -1
    return sorted(rows, key=lambda r: (r['width'],r['seed'],r['layout'],r['ordinal']))


def attach(rows, labels):
    idx = unique(labels)
    require(unique(rows).keys() == idx.keys(), 'outcome mismatch')
    base = defaultdict(set)
    for r in rows:
        lab = idx[key(r)]
        require(set(lab)=={'event_id','pair_id','Y','T_A','T_BC','repeat'}, 'unexpected label columns')
        for k in ('Y','T_A','T_BC','repeat'):
            r[k] = int(lab[k])
        require(r['Y']==r['T_A']-r['T_BC'] and r['repeat'] in (0,1), 'bad outcome')
        base[r['pair_id']].add(r['T_A'])
    require(all(len(v)==1 for v in base.values()), 'A time varies')
    return rows


def weight(rows, m):
    n = Counter(r['pair_id'] for r in rows)
    require(len(n)==m, 'condition count')
    w = np.array([1.0/(m*n[r['pair_id']]) for r in rows])
    mass = defaultdict(float)
    for r,v in zip(rows,w,strict=True):
        mass[r['instance']] += v
    require(len(mass)*2==m and abs(w.sum()-1)<EPS and all(abs(v-2/m)<EPS for v in mass.values()), 'mass')
    return w


def actions(b):
    require(math.isfinite(b), 'nonfinite prediction')
    return tuple(int(b>float(t)+EPS) for t in TAUS)


def event(row, b):
    out = {k:row[k] for k in (*META,'s','fold')}
    out.update(b=float(b), J=actions(b))
    return out


def fit_fold(rows, fold):
    train = [r for r in rows if r['fold']!=fold]
    test = [r for r in rows if r['fold']==fold]
    require(len(test)==SIZES[fold] and len(train)==1819-len(test), 'fold size')
    require(not {r['instance'] for r in train} & {r['instance'] for r in test}, 'circuit split')
    require(all(len({r['instance'] for r in test if r['width']==w})==4 for w in (32,40)), 'strata')
    w = weight(train,64)
    v = weight(test,16)
    def matrix(data):
        return np.array([[r[k] for k in COLS] for r in data],dtype=np.float64)
    x = matrix(train)
    y = np.array([r['Y'] for r in train],dtype=np.float64)
    mean = w @ x
    sd = np.sqrt(w @ ((x-mean)**2))
    use = sd > EPS
    def design(x):
        return np.column_stack((np.ones(len(x)), (x[:,use]-mean[use])/sd[use]))
    z = design(x)
    reg = np.diag([0.] + [0.1]*int(use.sum()))
    beta = np.linalg.solve(z.T @ (w[:,None]*z)+reg, z.T @ (w*y))
    u = np.sqrt(w)
    alt = np.linalg.lstsq(np.vstack((z*u[:,None],np.sqrt(reg))),
                          np.r_[u*y,np.zeros(len(beta))],rcond=None)[0]
    held = design(matrix(test))
    b, ref = -held @ beta, -held @ alt
    error = float(np.max(np.abs(b-ref)))
    differing = sum(actions(a)!=actions(b2) for a,b2 in zip(b,ref,strict=True))
    require(error<=1e-8 and differing==0,'inconsistent fits')
    record = dict(fold=fold,train=len(train),test=len(test),train_weight=float(w.sum()),
                  test_weight=float(v.sum()),train_conditions=64,test_conditions=16,
                  train_circuits=32,test_circuits=8,overlap=0,
                  feature_order=COLS,mean=mean.tolist(),sd=sd.tolist(),
                  kept=[k for k,ok in zip(COLS,use) if ok],
                  dropped=[k for k,ok in zip(COLS,use) if not ok],
                  intercept=float(beta[0]),coef=beta[1:].tolist(),
                  max_abs_prediction_diff=error,action_disagreements=differing)
    return record,[event(r,a) for r,a in zip(test,b,strict=True)]


def choose(summary):
    require({r['tau'] for r in summary}==set(TAUS) and len(summary)==6, 'candidate set')
    best = max(r['delta_BC'] for r in summary)
    if best <= EPS:
        return 'inf'
    tied = [r for r in summary if best-r['delta_BC']<=EPS]
    low = min(r['p'] for r in tied)
    return max((r['tau'] for r in tied if r['p']-low<=EPS),key=float)


def select(rows, m):
    w = weight(rows,m)
    y = np.array([r['Y'] for r in rows])
    candidates = []
    for i,tau in enumerate(TAUS):
        j = np.array([r['J'][i] for r in rows])
        candidates.append(dict(tau=tau,p=float(w@j),delta_BC=float(w@(-j*y))))
    t = choose(candidates)
    return dict(tau=t,candidates=candidates,reason={
        '0':'keep_original','inf':'no_positive_candidate'}.get(t,'positive_gain_then_lower_p_then_larger_tau'))


def comparisons(rows):
    return [dict(tau1=TAUS[i],tau2=TAUS[j],different=sum(r['J'][i]!=r['J'][j] for r in rows))
            for i,j in combinations(range(len(TAUS)),2)]


def flatten(rows):
    return [{**{k:v for k,v in r.items() if k!='J'},**dict(zip(JS,r['J'],strict=True))} for r in rows]


def reload_actions(records):
    for r in records:
        for k in ('seed','width','ordinal','step','s','fold'):
            r[k] = int(r[k])
        r['b'] = float(r['b'])
        r['J'] = tuple(int(r.pop(k)) for k in JS)
        require(r['J']==actions(r['b']),'action mismatch')
    return records
