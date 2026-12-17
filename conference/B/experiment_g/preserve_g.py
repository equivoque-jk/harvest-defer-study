"""Hash the original study before execution and verify byte preservation afterwards."""
from pathlib import Path
import hashlib, json, sys, datetime
ROOT=Path('results/followup/G')
def sha(p):
    with p.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()
def inventory():
    old=[p for d in ['harvest/src','study','experiment_d','experiment_e','experiment_f','results','reports','plans','inputs','docs'] for p in Path(d).rglob('*')
         if p.is_file() and ROOT not in p.parents and p.name not in ('B_experiment_G.md','G_center_vs_leaves_v2.md') and p.name!='.DS_Store']
    old.extend(p for p in Path('.').iterdir() if p.is_file() and not p.name.startswith('.'))
    return {str(p):sha(p) for p in sorted(old)}
def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    snapshot=ROOT/'preserved_sha256.json'
    before=sys.argv[1]=='before'
    if before and snapshot.exists(): raise FileExistsError(snapshot)
    vals=inventory()
    if before:
        with snapshot.open('x') as f:json.dump(vals,f,indent=1)
        print(len(vals),sha(snapshot))
    else:
        original=json.loads(snapshot.read_text())
        diff=sorted(k for k in vals.keys()|original.keys() if vals.get(k)!=original.get(k))
        report=dict(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),passed=not diff,protected_count=len(original),
                    changed_missing_or_added=diff,inventory_sha256=sha(snapshot),scope='Existing harvest/src, study, experiment_d, experiment_e, experiment_f, results, reports, plans, inputs, docs and top-level regular files, except new G plan and outputs and .DS_Store')
        (ROOT/'preservation_check.json').write_text(json.dumps(report,indent=2)+'\n')
        print(report)
        if diff:raise ValueError('Check unexpected differences')
if __name__=='__main__': main()
