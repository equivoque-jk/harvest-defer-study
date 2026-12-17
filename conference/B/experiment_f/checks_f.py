"""Reproduce the pilot prechecks in a clean study copy; never overwrite frozen test records."""
import sys, subprocess
from common_f import F,check,read,sha,save,now

if __name__=='__main__':
    check(not (F/'unit_checks.json').exists() and not (F/'pilot/manifest.json').exists(),'frozen pilot')
    if not (F/'observer_checks.json').exists():
        subprocess.run([sys.executable,'-B','experiment_f/test_policy_f.py'],check=True)
    cmd=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider',
         'experiment_f/test_policy_f.py','experiment_f/test_verify_f.py']
    r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(r.stdout)
    check(r.returncode==0 and read(F/'observer_checks.json')['passed'],'checks')
    save(F/'unit_checks.json',dict(passed=True,command=cmd,output=r.stdout,observer=sha(F/'observer_checks.json'),
                                   tests={k:sha(k) for k in cmd[-2:]},time=now()))
