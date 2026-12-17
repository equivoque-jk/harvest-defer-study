"""Recreate the pre-heldout lock in a clean copy. Do not replace an existing lock."""
from common_f import *
from audit_f import grids
if __name__=='__main__':
    prior,new,grid=grids()
    check(len(grid)==2008 and read(F/'prior/validation.json')['passed'],'prior')
    for src in CODE.glob('*.py'): compile(src.read_text(),str(src),'exec')
    check(not (F/'analysis_lock.json').exists() and not (F/'new/manifest.json').exists(),'lock')
    save(F/'analysis_lock.json',dict(time=now(),plan=sha(PLAN),grid=new['grid_id'],sources={str(p):sha(p) for p in sorted(CODE.rglob('*.py'))}))
