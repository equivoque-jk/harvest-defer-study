from policy_d import normalize as base,score_for
def normalize(policy):
    return "N" if policy=="N" else base(policy)
