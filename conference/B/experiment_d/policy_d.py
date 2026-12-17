"""Policy names and the only rank key used by D's final-drop loop."""
D1=('O','K','C','L','KC','KL','CL','KCL')
D2=('CK','CKL')
POLICIES=D1+D2
ALIASES={'congestion':'CL','criticality':'KCL'}
def normalize(p):
    p=ALIASES.get(p,p)
    if p not in POLICIES:raise ValueError(f'Unknown Harvest defer policy: {p}')
    return p
def score_for(p,k,c,l):
    # Higher key drops first. Empty tuple ties resolve by stable candidate order.
    if p=='O':return ()
    fields={'K':-k if k is not None else None, 'C':c, 'L':l}
    return tuple(fields[ch] for ch in p)
