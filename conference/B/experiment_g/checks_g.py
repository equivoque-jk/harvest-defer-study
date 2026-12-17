"""Isolated G diagnostics controls and independent unit checks."""
from common_f import check,read,save,sha,now,Path
import subprocess,sys
G=Path('results/followup/G')
if __name__=='__main__':
    check(not (G/'pilot/manifest.json').exists(),'pilot locked')
    if not (G/'observer_checks.json').exists():
        subprocess.run([sys.executable,'-B','experiment_g/test_policy_g.py'],check=True)
    cmd=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider','experiment_g/test_policy_g.py','experiment_g/test_verify_g.py']
    res=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(res.stdout)
    check(res.returncode==0 and read(G/'observer_checks.json')['passed'],'test failure')
    save(G/'unit_checks.json',dict(passed=True,tests=cmd,output=res.stdout,checked=now(),observer=sha(G/'observer_checks.json'),sha256={k:sha(k)for k in cmd[-2:]}))
