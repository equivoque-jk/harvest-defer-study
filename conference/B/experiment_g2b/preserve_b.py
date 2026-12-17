"""Hash the pre-G2b research corpus independently from the archived G checks."""
import sys, hashlib
from pathlib import Path
from common_f import read,save,check,now,sha
ROOT=Path('results/followup/G2b')
NEW={Path('plans/G2b_one_step_lookahead_v2.md'),Path('reports/B_experiment_G2b.md')}
def inventory():
    frozen={}
    folders=['harvest/src','study','experiment_d','experiment_e','experiment_f','experiment_g','experiment_g2','results','reports','plans','inputs','docs']
    entries=[p for d in folders for p in Path(d).rglob('*') if ROOT not in p.parents and p not in NEW]
    entries.extend(p for p in Path('.').iterdir() if not p.name.startswith('.'))
    for p in sorted(entries):
        if p.is_file() and p.name!='.DS_Store':
            with p.open('rb') as f:
                frozen[str(p)]=hashlib.file_digest(f,'sha256').hexdigest()
    return frozen
if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    src=ROOT/'prior_sha256.json'
    if sys.argv[1]=='before':
        check(not src.exists(),'snapshot exists')
        state=inventory()
        check(sha(ROOT.parent/'G/manifest.json')=='c01d3c4c400ad6bb9b063bbb9debe60b0ba85ecb8f4e6ca94022fcc26a833356','G archive')
        check(all(state.get(k)==v for k,v in read(ROOT.parent/'G/manifest.json')['sha256'].items()),'prior G inventory changed')
        check(sha(ROOT.parent/'G2/manifest.json')=='739e4d93e7295716362c1b8320c477006be65bbbeda6386037f1443fa89f46cb','G2 archive')
        check(all(state.get(k)==v for k,v in read(ROOT.parent/'G2/manifest.json')['sha256'].items()),'prior G2 inventory changed')
        save(src,state)
        print(len(state),sha(src),now())
    else:
        check(sys.argv[1]=='after','usage')
        prev=read(src)
        state=inventory()
        diff=sorted(k for k in prev.keys()|state.keys() if prev.get(k)!=state.get(k))
        out=dict(passed=not diff,prior_files=len(prev),compared=now(),changed_added_missing=diff,prior_sha256=sha(src))
        save(ROOT/'preservation_check.json',out)
        print(str(out)[:600])
        check(not diff,'protected files changed')
