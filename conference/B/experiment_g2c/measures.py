"""Pure G2c summaries. All treatment contrasts are logical steps relative to BC.
No IO. Rows must be pre-joined and any repeat exclusion already applied.
"""
from collections import defaultdict
import hashlib
import json
import numpy as np

TAUS = ("0", "0.25", "0.5", "1", "2", "inf")
QS = (0., .025, .05, .10, .15, .20, .25, 1.)
EPS = 1e-12
TOL = 1e-10
SEED = 161216
REPS = 10000


def require(ok, label):
    if not ok:
        raise ValueError(label)


def close(left, right, label):
    require(np.all(np.abs(np.asarray(left) - right) <= TOL), label)


def rank_mass(score, target):
    """A group of tied scores shares the remaining expected count equally."""
    score = np.asarray(score, dtype=float)
    require(0 <= target <= len(score) and np.isfinite(score).all(), "invalid rank")
    _, inverse, counts = np.unique(-score, return_inverse=True, return_counts=True)
    before = np.cumsum(counts) - counts
    mass = np.clip((target - before) / counts, 0., 1.)[inverse.reshape(-1)]
    close(mass.sum(), target, "rank mass")
    return mass


def _condition(rows):
    first = rows[0]
    meta = {k: first[k] for k in ("pair_id", "instance", "width", "seed", "layout", "fold")}
    require(all(r[k] == v for r in rows for k, v in meta.items()), "unstable condition")
    n = len(rows)
    b = np.array([r["b"] for r in rows], float)
    y = np.array([r["Y"] for r in rows], float)
    s = np.array([r["s"] for r in rows], float)
    j = np.array([r["J"] for r in rows], float).T
    require(all(np.isfinite(x).all() for x in (b, y, s)), "invalid data")
    require(np.array_equal(j, b[None, :] > np.array(TAUS, float)[:, None] + EPS), "frozen J")
    require((np.diff(j, axis=0) <= 0).all(), "nested protection")
    meta["n"] = n
    h = int(j[0].sum())
    d0 = -(j[0] @ y) / n
    mu = y.mean()

    def item(mask):
        n_a = int(mask.sum())
        gain = -mask * y
        oracle = -rank_mass(-y, n_a) @ y / n
        require(oracle >= max(gain.mean(), -(n_a / n) * mu) - TOL, "fixed-count oracle")
        return dict(n=n, k=n_a, mu=mu, p=n_a / n, delta_BC=gain.mean(),
                    M=-(n_a / n) * mu, S=np.maximum(gain, 0).mean(),
                    L=np.maximum(-gain, 0).mean(), oracle=oracle,
                    saved_n=(gain > 0).sum(), missed_n=(gain < 0).sum(),
                    tie_n=((mask == 1) & (y == 0)).sum(),
                    max_saved=max(0., gain.max()), max_missed=max(0., -gain.min()))

    curve = []
    for mask in j:
        row = item(mask)
        k = row["k"]
        row.update(h=h, p0=h/n, d0=d0, T=(k / h) * d0 if h else 0.)
        curve.append(row)

    ranks = []
    for q in QS:
        val = -rank_mass(b, n*q) @ y / n
        oracle = -rank_mass(-y, n*q) @ y / n
        require(oracle >= max(val, -q*mu) - TOL, "uniform-rate oracle")
        ranks.append(dict(delta_BC=val, random=-q*mu, oracle=oracle, vs_random=val+q*mu))
    simple = (s <= 0).astype(float)
    baselines = [item(x) for x in (np.ones(n), np.zeros(n), simple)]
    details = []
    for mask in (s < 0, s == 0, s > 0):
        details.append(dict(count=int(mask.sum()), mass=mask.mean(), mean_Y_contribution=(mask*y).mean(),
                            s_delta_BC=-(mask*simple*y).mean(),
                            MSNR_delta_BC=-(mask*j[0]*y).mean()))
    return meta, curve, ranks, baselines, details


def _draws(metas):
    by_instance = defaultdict(list)
    for i, m in enumerate(metas):
        by_instance[m["instance"]].append(i)
    ids = list(by_instance.values())   # already sorted by width, seed
    require(len(ids) == 40 and all(len(i) == 2 for i in ids), "paired bootstrap")
    require(all({metas[i]["layout"] for i in pair} == {"compact", "spaced"} for pair in ids),
            "bootstrap layouts")
    strata = [(metas[a]["width"], metas[a]["seed"]) for a, _ in ids]
    require(len(set(strata)) == 40 and [w for w, _ in strata] == [32]*20 + [40]*20,
            "bootstrap strata")
    idx = np.random.default_rng(SEED).integers(0, 20, size=(REPS, 2, 20))
    digest = hashlib.sha256(json.dumps(idx.tolist(), separators=(",", ":")).encode()).hexdigest()
    indices = (idx + np.array([0, 20])[None, :, None]).reshape(REPS, 40)
    counts = np.zeros((REPS, 40), dtype=int)
    np.add.at(counts, (np.arange(REPS)[:, None], indices), 1)
    require((counts.reshape(REPS, 2, 20).sum(axis=2) == 20).all(), "draw multiplicity")
    weights = np.zeros((REPS, 80))
    for i, pair in enumerate(ids):
        weights[:, pair] = counts[:, i, None]/80
    close(weights.sum(axis=1), 1., "bootstrap mass")
    return weights, dict(seed=SEED, reps=REPS, draws_sha256=digest)


def _groups(metas):
    """One row of normalized condition weights per requested view."""
    n = len(metas)
    views = [("threshold", {}, list(range(n)))]
    circuits = defaultdict(list)
    for i, m in enumerate(metas):
        views.append(("conditions", dict(m), [i]))
        circuits[m["instance"]].append(i)
    for instance, positions in circuits.items():
        info = {k: metas[positions[0]][k] for k in ("instance", "width", "seed", "fold")}
        views.append(("circuits", info, positions))
        if len(circuits) > 1:
            views.append(("leave_one", {"excluded": instance},
                          [i for i in range(n) if i not in positions]))
    for key in ("width", "layout"):
        for value in sorted(set(m[key] for m in metas)):
            views.append(("subgroups", dict(field=key, value=value),
                          [i for i, m in enumerate(metas) if m[key] == value]))
    w = np.zeros((len(views), n))
    for i, (_, _, pos) in enumerate(views):
        w[i, pos] = 1. / len(pos)
    close(w.sum(axis=1), 1., "view mass")
    return views, w


def _ratio(x, y):
    return np.divide(x, y, out=np.full_like(x, np.nan), where=(y > 0))


def _values(items, w, thinning):
    """Nonlinear contrasts recomputed separately for each draw/view."""
    names = ["mu", "p", "delta_BC", "M", "S", "L", "oracle"]
    if thinning:
        names += ["T", "p0", "d0"]
    matrix = np.array([[item[key] for key in names] for item in items])
    vals = dict(zip(names, (w @ matrix).T))
    for sign, k in (("saved", "saved_n"), ("tie", "tie_n"), ("missed", "missed_n")):
        vals[sign+"_weight"] = w @ np.array([r[k]/r["n"] for r in items])
    d, p, mu, m = (vals[k] for k in ("delta_BC", "p", "mu", "M"))
    vals.update(G=mu+d, U=-p*mu, between=m, condition_mix=m+p*mu,
                within=d-m, per_protection=_ratio(d, p), oracle_gap=vals["oracle"]-d)
    close(vals["S"] - vals["L"], d, "loss accounting")
    close(vals["saved_weight"] + vals["tie_weight"] + vals["missed_weight"], p, "outcome shares")
    close(vals["U"] + vals["condition_mix"] + vals["within"], d, "three components")
    if thinning:
        t, p0, d0 = (vals[k] for k in ("T", "p0", "d0"))
        keep = _ratio(p, p0)
        v = np.where(p0 == 0, 0., keep*d0)
        vals.update(keep=keep, V=v, frequency=v-d0, allocation=t-v, selection=d-t,
                    vs_zero=d-d0, removed_share=p0-p)
        close(vals["frequency"] + vals["allocation"] + vals["selection"], d-d0,
              "thinning components")
    return vals


def _point(vals, index):
    return {k: float(v[index]) if np.isfinite(v[index]) else None for k, v in vals.items()}


def _intervals(row, vals, start):
    for k, series in vals.items():
        sample = series[start:]
        values = sample[np.isfinite(sample)]
        if k in ("per_protection", "keep"):
            row[k+"_valid"] = len(values)
        else:
            require(len(values) == REPS, "missing bootstrap metric")
        if len(values):
            lo, hi = np.percentile(values, [2.5, 97.5], method="linear")
            row[k+"_lo"], row[k+"_hi"] = float(lo), float(hi)
        else:
            row[k+"_lo"], row[k+"_hi"] = None, None


def _counts(row, metas, items, pos, thinning):
    def total(key):
        return int(sum(items[i][key] for i in pos))

    def count(pred):
        selected = [i for i in pos if pred(items[i])]
        return len(selected), len({metas[i]["instance"] for i in selected})

    active, circuits = count(lambda a: a["k"] > 0)
    row.update(events=total("n"), conditions=len(pos), circuits=count(lambda a: True)[1],
               A_choices=total("k"), raw_p=total("k")/total("n"),
               active_conditions=active, active_circuits=circuits,
               saved_n=total("saved_n"), tie_n=total("tie_n"), missed_n=total("missed_n"),
               max_saved=float(max(items[i]["max_saved"] for i in pos)),
               max_missed=float(max(items[i]["max_missed"] for i in pos)))
    require(row["A_choices"] == row["saved_n"]+row["tie_n"]+row["missed_n"], "A counts")
    if thinning:
        part, partial_c = count(lambda a: 0 < a["k"] < a["h"])
        row.update(partial_conditions=part, partial_circuits=partial_c,
                   selection_evaluable=int(part > 0),
                   no_original_conditions=count(lambda a: a["h"] == 0)[0],
                   dropped_conditions=count(lambda a: a["h"] > 0 and a["k"] == 0)[0],
                   retained_conditions=count(lambda a: a["h"] > 0 and a["k"] == a["h"])[0],
                   changed_from_zero=total("h")-total("k"))
        if not part:
            close(row["selection"], 0., "no choice within original")
        require(sum(row[k] for k in ("partial_conditions", "no_original_conditions",
                                     "dropped_conditions", "retained_conditions")) == len(pos),
                "condition partition")


def analyze(rows, boot=False):
    """Return serializable tables, one dictionary per CSV row, without IO."""
    groups = defaultdict(list)
    keys = set()
    for r in rows:
        key = r["pair_id"], r["event_id"]
        require(key not in keys, "duplicate event")
        keys.add(key)
        groups[r["pair_id"]].append(r)
    require(bool(groups), "empty sample")
    ordered = sorted(groups.values(), key=lambda x: tuple(x[0][k] for k in ("width", "seed", "layout")))
    metas, curves, ranks, bases, s_parts = zip(*(_condition(r) for r in ordered))
    out = defaultdict(list)
    views, w = _groups(metas)
    if boot:
        bw, stamp = _draws(metas)
        out["draws"].append(stamp)
        w = np.vstack([w, bw])
    first_draw = len(views)
    prev = None
    seen = {}
    for tau, items in zip(TAUS, zip(*curves)):
        vals = _values(items, w, True)
        # With strictly nested threshold sets equal k_i implies identical event masks.
        key = tuple(r["k"] for r in items)
        first = seen.setdefault(key, tau)
        for index, (name, meta, pos) in enumerate(views):
            row = dict(meta, tau=tau, **_point(vals, index))
            _counts(row, metas, items, pos, True)
            if index == 0:
                row["first_identical_tau"] = first
                if boot:
                    _intervals(row, vals, first_draw)
            out[name].append(row)
        if prev is not None:
            before, last, counts = prev
            changes = dict(restored_BC=last["L"]-vals["L"], foregone_A=last["S"]-vals["S"],
                           delta_change=vals["delta_BC"]-last["delta_BC"],
                           removed_share=last["p"]-vals["p"])
            close(changes["restored_BC"]-changes["foregone_A"], changes["delta_change"], "adjacent")
            band = dict(from_tau=before, to_tau=tau, removed_n=sum(counts)-sum(key), **_point(changes, 0))
            if boot:
                _intervals(band, changes, first_draw)
            out["bands"].append(band)
        prev = tau, vals, key
    for q, items in zip(QS, zip(*ranks)):
        vals = {k: w @ np.array([item[k] for item in items]) for k in items[0]}
        row = dict(q=q, **_point(vals, 0))
        if boot:
            _intervals(row, vals, first_draw)
        out["rank"].append(row)
    for name, items in zip(("A", "BC", "s"), zip(*bases)):
        vals = _values(items, w, False)
        row = dict(model=name, **_point(vals, 0))
        _counts(row, metas, items, views[0][2], False)
        if boot:
            _intervals(row, vals, first_draw)
        out["baselines"].append(row)
    for group, items in zip(("s<0", "s=0", "s>0"), zip(*s_parts)):
        vals = {k: w @ np.array([item[k] for item in items]) for k in items[0] if k != "count"}
        row = dict(group=group, count=sum(r["count"] for r in items), **_point(vals, 0))
        if boot:
            _intervals(row, vals, first_draw)
        out["s_details"].append(row)
    close(out["rank"][0]["delta_BC"], 0., "rank BC")
    close(out["rank"][-1]["delta_BC"], out["baselines"][0]["delta_BC"], "rank A")
    close(out["threshold"][-1]["delta_BC"], 0., "always BC")
    close(out["threshold"][0]["selection"], 0., "always keep")
    close(sum(r["s_delta_BC"] for r in out["s_details"]), out["baselines"][2]["delta_BC"], "s parts")
    close(sum(r["MSNR_delta_BC"] for r in out["s_details"]), out["threshold"][0]["delta_BC"], "s MSNR")
    return dict(out)
