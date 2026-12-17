import unittest
import subprocess
import sys
import numpy as np
import model as m
import measures


class TestModel(unittest.TestCase):
    def test_threshold_ends(self):
        self.assertEqual(m.TAUS,measures.TAUS)
        self.assertEqual(m.actions(0.),(0,)*6)
        self.assertEqual(m.actions(2.),(1,1,1,1,0,0))
        self.assertEqual(m.actions(1e-12),(0,)*6)
        self.assertEqual(m.actions(.25+1e-12),(1,0,0,0,0,0))
        self.assertEqual(m.actions(.25+2e-12),(1,1,0,0,0,0))
        for x in (np.inf,-np.inf,np.nan):
            with self.assertRaises(ValueError):
                m.actions(x)

    def test_selector(self):
        def decision(ds):
            return m.choose([dict(tau=t,p=p,delta_BC=d)
                             for t,p,d in zip(m.TAUS,[.3,.2,.1,.1,.05,0.],ds,strict=True)])
        self.assertEqual(decision([0,1e-12,0,0,0,0]),'inf')
        self.assertEqual(decision([-.1,-1,-.2,0,0,0]),'inf')
        self.assertEqual(decision([1,1,1,1,.9,0]),'1')
        self.assertEqual(decision([1,1-5e-13,.1,.1,0,0]),'0.25')
        self.assertEqual(decision([1,1-2e-12,.1,.1,0,0]),'0')

    def test_weights_and_join(self):
        rows = [dict(pair_id=p,event_id=i,instance='a') for p,n in [('x',1),('y',3)] for i in range(n)]
        self.assertTrue(np.allclose(m.weight(rows,2),[.5,1/6,1/6,1/6]))
        with self.assertRaises(ValueError):
            m.weight(rows,80)
        with self.assertRaises(ValueError):
            m.unique(rows+[rows[0]])
        with self.assertRaises(ValueError):
            m.attach(rows,[])

    def test_no_validation_fit(self):
        # A feature that varies only in the held-out fold must be removed.
        rows=[]
        for f,n in enumerate(m.SIZES):
            for i in range(n):
                x = dict(fold=f,pair_id=f'{f}_{i%16}',instance=f'{f}_{i%8}',
                         layout=('spaced' if i%16>=8 else 'compact'),
                         seed=10*f+i%8,width=32 if i%8<4 else 40,ordinal=2+i//16,
                         event_id=str(i),step=i,s=1,Y=i%4-1)
                x.update({k:float(i%7) for k in m.COLS})
                x['g']=i if f==0 else 1
                rows.append(x)
        fit, acts=m.fit_fold(rows,0)
        self.assertIn('g',fit['dropped'])
        for x in rows:
            if x['fold']==0:
                x['Y']=-12345
        self.assertEqual((fit,acts),m.fit_fold(rows,0))
        self.assertEqual(acts,m.reload_actions(m.flatten(acts)))

    def test_read_guards(self):
        script = """
import run_c as c
import sys
c.guard(sys.argv[1])
for name in ['learning/NEW_labels.csv','manifest.json','audit.json','cases/BC_saved.json','policy_value.csv']:
    try:
        (c.B/name).open('rb').close()
    except PermissionError:
        continue
    raise AssertionError(name)
"""
        for phase in ('pilot','train','predict'):
            subprocess.run([sys.executable,'-B','-c',"import sys;sys.path.insert(0,'experiment_g2c')\n"+script,phase],
                           check=True)

    def test_frozen_actions(self):
        x = dict(pair_id='x',event_id='a',instance='i',seed=1,width=32,layout='spaced',ordinal=2,
                 step=3,s=1,fold=1)
        out = m.flatten([m.event(x,0.1)])
        out[0]['J1']=1
        with self.assertRaises(ValueError):
            m.reload_actions(out)


if __name__=="__main__":
    unittest.main()
