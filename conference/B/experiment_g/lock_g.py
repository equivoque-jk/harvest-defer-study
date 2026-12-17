"""Record the analysis inventory after G0 for a new study copy."""
from run_g import *
if __name__=='__main__':
    d=read(G/'G0/validation.json')
    check(d['passed'] and d['totals']['targets']==6150 and d['totals']['matched_F']==2008,'G0')
    for p in CODE.rglob('*.py'):compile(p.read_text(),str(p),'exec')
    check(not (G/'analysis_lock.json').exists() and not (G/'G1/manifest.json').exists(),'existing lock')
    save(G/'analysis_lock.json',dict(time=now(),plan_sha256=sha(PLAN),g0=sha(G/'G0/validation.json'),files={str(p):sha(p)for p in sorted(CODE.rglob('*.py'))}))
