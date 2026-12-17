"""Read-only audit of D's F1 KCL/CKL records. No scheduler or E modules used.

From conference/B: .venv/bin/python -B experiment_e/d_review.py
"""
import csv
import gzip
import hashlib
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

SRC = Path("results/followup/D")
OUT = Path("results/followup/E/d_review")
POLICIES = ("KCL", "CKL")
SHAPES = ("edge", "P3", "triangle")
RUNS_SHA = "b6491c79a8b6c71529e62acc061b5fc2141b9664509f822b39506bd8b858e489"
FAMILIES = ("전체", "qaoa", "harvest_random")


def check(test, message):
    if not test:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def text(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def source(file):
    with (SRC/file).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_run(r):
    data = Path(r["raw_file"]).read_bytes()
    check(sha(data) == r["raw_sha256"], f"{r['run_id']} raw SHA-256")
    raw = json.loads(gzip.decompress(data))
    check(raw["pair_id"] == r["pair_id"] and raw["run_id"] == r["run_id"]
          and raw["policy"] == {"KCL": "criticality", "CKL": "CKL"}[r["policy"]]
          and raw["status"] == r["status"] == "complete" and raw["completed"]
          and raw["identity"]["supply"]["cooldown"] == 1
          and raw["makespan"] == int(r["makespan"]) == 1+max(v["step"] for v in raw["schedule"])
          and len(raw["decisions"]) == int(r["defers"]), "run metadata")
    return raw


def graph(event):
    """Build a simple graph on active routes. An isolated route is not a drop candidate."""
    cells = {x["operation"]: set(map(tuple, x["route_cells"])) for x in event["active_routes"]}
    weights = [(i, j, len(cells[i] & cells[j])) for i, j in itertools.combinations(cells, 2)
               if cells[i] & cells[j]]
    degree = Counter(i for a, b, _ in weights for i in (a, b))
    candidates = event["candidates"]
    check(2 <= len(cells) <= 3 and 1 <= len(weights) <= 3 and
          [c["operation"] for c in candidates] == [i for i in cells if degree[i]],
          "active routes and eligible candidates")
    shape = SHAPES[len(weights)-1]
    hot = {p for p, n in Counter(p for s in cells.values() for p in s).items() if n > 1}
    check(all(c["conflict_count"] == len(hot & cells[c["operation"]])
              and c["route_size"] == len(cells[c["operation"]]) for c in candidates), "C/L consistency")
    return shape, degree, weights


def choices(event):
    # max() retains the indexed order on a complete tie.
    rows = event["candidates"]
    k = max(rows, key=lambda x: (-x["criticality"], x["conflict_count"], x["route_size"]))
    c = max(rows, key=lambda x: (x["conflict_count"], -x["criticality"], x["route_size"]))
    return k["operation"], c["operation"]


def first_state(left, right):
    for j, (p, q) in enumerate(itertools.zip_longest(left["decisions"], right["decisions"])):
        check(p is not None and q is not None and all(p[k] == q[k] for k in
              ("common_state_id", "step", "drop_index", "active_routes", "overfull", "candidates")),
              "not a common prefix")
        if p["chosen"] != q["chosen"]:
            t = p["step"]
            check(left["admission"][:t+1] == right["admission"][:t+1] and
                  [x for x in left["schedule"] if x["step"] < t] ==
                  [x for x in right["schedule"] if x["step"] < t], "shared execution prefix")
            return j, p
    check(left["schedule"] == right["schedule"], "same choices but different schedules")
    return None, None


def review_pair(refs, div, endpoints, counts, examples):
    left, right = [read_run(refs[p]) for p in POLICIES]
    check(left["identity"] == right["identity"] and left["criticalities"] == right["criticalities"]
          and left["operations"] == right["operations"], "paired inputs")
    r = refs["KCL"]
    row = {k: r[k] for k in ("pair_id", "instance", "family", "width", "seed", "layout", "supply")}
    pair = r["pair_id"]
    first, event = first_state(left, right)
    check((str(first) if event else "") == div["decision_index"], f"{pair} first event")
    for pos, (p, raw) in enumerate(zip(POLICIES, (left, right))):
        check(int(endpoints[p]) == raw["makespan"], "endpoint mismatch")
        row[p] = raw["makespan"]
        for field in ("run_id", "raw_file", "raw_sha256"):
            row[p+"_"+field] = refs[p][field]
        for i, d in enumerate(raw["decisions"]):
            shape = graph(d)[0]
            a, b = choices(d)
            check((a, b)[pos] == d["chosen"] and (shape != "edge" or a == b), "policy replay")
            for family in ("전체", r["family"]):
                for scope in (["all_drops"] + (["first_drop"] if i == 0 else []) +
                              (["first_divergence"] if i == first else [])):
                    bucket = counts[family, p, scope, shape]
                    bucket["events"] += 1
                    bucket["disagreements"] += int(a != b)
                    bucket["pairs"].add(pair)
                    bucket["inputs"].add(r["instance"])
    delta = right["makespan"] - left["makespan"]
    row.update(P1=delta, winner="CKL" if delta < 0 else "KCL" if delta > 0 else "동률",
               topology="분기 없음", outcome="분기 없음", first_choice=int(event is not None))
    if event is None:
        check(not delta and not div["t_drop"], "absent first choice")
        return row
    shape, degree, weights = graph(event)
    t = event["step"]
    check(shape in ("P3", "triangle") and event["drop_index"] == 0 and
          event["common_state_id"] == div["first_state_id"] and t == int(div["t_drop"]),
          "unexpected first divergence state")
    commits, drops = {}, {}
    for p, raw, field in zip(POLICIES, (left, right), ("baseline", "variant")):
        commits[p] = sorted(x["operation"] for x in raw["schedule"] if x["step"] == t)
        drops[p] = [x["chosen"] for x in raw["decisions"] if x["step"] == t]
        check(commits[p] == json.loads(div[field+"_commits"]) and
              drops[p][0] == int(div[field+"_defer"]), "independent first-step replay")
        row[p+"_executed"] = text(commits[p])
        row[p+"_dropped"] = text(drops[p])
        row[p+"_count"] = len(commits[p])
    scores = {c["operation"]: c["criticality"] for c in event["candidates"]}
    row.update(topology=shape, outcome=shape, step=t, decision_index=first,
               common_state_id=event["common_state_id"], overlap_edges=text(weights),
               candidates_id_K_C_L=text([[v["operation"], v["criticality"], v["conflict_count"],
                                         v["route_size"]] for v in event["candidates"]]),
               count_CKL_minus_KCL=len(commits["CKL"])-len(commits["KCL"]),
               identical_exec=int(commits["KCL"] == commits["CKL"]))
    if shape == "P3":
        center, = [i for i, n in degree.items() if n == 2]
        leaves = sorted(set(scores)-{center})
        gap = scores[center]-max(scores[x] for x in leaves)
        protected = center in commits["KCL"]
        check(drops["CKL"] == [center] and commits["CKL"] == leaves and
              len(commits["KCL"]) == 1 and drops["KCL"][0] in leaves, "P3 independent sets")
        check(gap == 0 or protected == (gap > 0), "strict K decision")
        row.update(center=center, leaves=text(leaves), center_gap=gap,
                   strict_center=int(gap > 0), outcome="중심 실행" if protected else "끝점 하나 실행")
    else:
        check(len(commits["KCL"]) == len(commits["CKL"]) == 1, "triangle occupancy")
    if r["seed"] in ("204007", "204008"):
        successors = {i: [v["id"] for v in left["operations"] if i in v["predecessors"]] for i in scores}
        relevant = sorted(set(scores).union(*successors.values()))
        data = dict(summary=row, first_drop_state=event, direct_successors=successors)
        for p, raw in zip(POLICIES, (left, right)):
            data[p] = dict(drops=drops[p], executed=commits[p], makespan=raw["makespan"],
                           completion_steps={x["operation"]: x["step"] for x in raw["schedule"]
                                             if x["operation"] in relevant})
        examples[pair] = data
    return row


def group(family, label, items):
    R = [x for x in items if family == "전체" or x["family"] == family]
    diffs = [x for x in R if x["first_choice"]]
    gap = sum(x["P1"] for x in R)
    return dict(family=family, group=label, conditions=len(R),
                circuits=len({x["instance"] for x in R}), first_choice=len(diffs),
                more_CKL=sum(x["count_CKL_minus_KCL"] > 0 for x in diffs),
                equal_count=sum(x["count_CKL_minus_KCL"] == 0 for x in diffs),
                more_KCL=sum(x["count_CKL_minus_KCL"] < 0 for x in diffs),
                identical_exec=sum(x["identical_exec"] for x in diffs),
                CKL_wins=sum(x["P1"] < 0 for x in R), ties=sum(x["P1"] == 0 for x in R),
                KCL_wins=sum(x["P1"] > 0 for x in R), P1_sum=gap, P1_mean=gap/len(R) if R else None)


def groups(rows):
    p3 = [r for r in rows if r["topology"] == "P3"]
    bins = {
        "전체": rows, "분기 없음": [r for r in rows if not r["first_choice"]],
        "최초 분기": [r for r in rows if r["first_choice"]],
        "edge": [r for r in rows if r["topology"] == "edge"],
        "P3": p3, "triangle": [r for r in rows if r["topology"] == "triangle"],
        "중심 실행": [r for r in p3 if r["outcome"] == "중심 실행"],
        "끝점 하나 실행": [r for r in p3 if r["outcome"] == "끝점 하나 실행"],
        "중심 격차 양수": [r for r in p3 if r["center_gap"] > 0],
        "중심 격차 0": [r for r in p3 if r["center_gap"] == 0],
        "중심 격차 음수": [r for r in p3 if r["center_gap"] < 0],
        "격차 0에서 중심 실행": [r for r in p3 if r["center_gap"] == 0 and r["outcome"] == "중심 실행"],
        "격차 0에서 끝점 실행": [r for r in p3 if r["center_gap"] == 0 and r["outcome"] == "끝점 하나 실행"],
    }
    return [group(f, label, entries) for f in FAMILIES for label, entries in bins.items()]


def verify(result, examples, counts):
    # Historical checks are assertions on raw-derived values, never selection filters.
    expected = {
        ("전체", "전체"): (160, 80, 109, 46, 5),
        ("전체", "최초 분기"): (139, 76, 109, 25, 5),
        ("전체", "P3"): (127, 72, 103, 21, 3),
        ("전체", "triangle"): (12, 12, 6, 4, 2),
        ("전체", "중심 실행"): (70, 52, 54, 14, 2),
        ("전체", "끝점 하나 실행"): (57, 46, 49, 7, 1),
        ("전체", "중심 격차 양수"): (61, 47, 47, 12, 2),
        ("qaoa", "중심 격차 양수"): (35, 25, 35, 0, 0),
        ("harvest_random", "중심 격차 양수"): (26, 22, 12, 12, 2),
        ("harvest_random", "최초 분기"): (59, 36, 29, 25, 5),
        ("qaoa", "최초 분기"): (80, 40, 80, 0, 0),
    }
    lookup = {(r["family"], r["group"]): r for r in result}
    for key, values in expected.items():
        fields = ("conditions", "circuits", "CKL_wins", "ties", "KCL_wins")
        check(tuple(lookup[key][field] for field in fields) == values, f"review counts {key}")
    check(lookup["전체", "P3"]["more_CKL"] == 127 and
          lookup["전체", "triangle"]["identical_exec"] == 10 and
          lookup["전체", "triangle"]["equal_count"] == 12, "first execution counts")
    compact = {s["summary"]["seed"]: s["summary"] for s in examples.values()
               if s["summary"]["layout"] == "compact"}
    for seed, values in (("204007", (9, 6, 214, 212)), ("204008", (9, 15, 213, 214))):
        check(tuple(compact[seed][field] for field in ("center_gap", "step", "KCL", "CKL")) == values,
              f"matched compact case {seed}")
    for policy, totals, divergent in (
        ("KCL", (21865, 7771, 1975), (0, 3936, 158)),
        ("CKL", (16513, 6576, 1795), (0, 2959, 113)),
    ):
        all_events = [counts["전체", policy, "all_drops", s] for s in SHAPES]
        check(tuple(x["events"] for x in all_events) == totals and
              tuple(x["disagreements"] for x in all_events) == divergent, f"{policy} topology")


def main():
    audit = json.loads((SRC/"audit.json").read_bytes())
    hashes = {name: sha((SRC/name).read_bytes()) for name in ("runs.csv", "makespans.csv", "divergence.csv")}
    check(audit["passed"] and hashes["runs.csv"] == RUNS_SHA and
          all(audit["files"][name] == value for name, value in hashes.items()), "D table hashes")
    pairs = defaultdict(dict)
    for r in source("runs.csv"):
        if r["supply"] == "F1" and r["policy"] in POLICIES:
            check(r["policy"] not in pairs[r["pair_id"]], "duplicate reference")
            pairs[r["pair_id"]][r["policy"]] = r
    endpoints = {x["pair_id"]: x for x in source("makespans.csv") if x["supply"] == "F1"}
    splits = {x["pair_id"]: x for x in source("divergence.csv")
              if (x["supply"], x["baseline"], x["variant"]) == ("F1", *POLICIES)}
    check(len(pairs) == 160 and pairs.keys() == endpoints.keys() == splits.keys() and
          all(set(x) == set(POLICIES) for x in pairs.values()), "F1 grid")
    counts = defaultdict(lambda: dict(events=0, disagreements=0, pairs=set(), inputs=set()))
    examples = {}
    rows = [review_pair(pairs[k], splits[k], endpoints[k], counts, examples) for k in sorted(pairs)]
    result = groups(rows)
    verify(result, examples, counts)
    topologies = []
    for family, policy, scope in itertools.product(FAMILIES, POLICIES,
                                                   ("all_drops", "first_drop", "first_divergence")):
        by_shape = {s: counts[family, policy, scope, s] for s in SHAPES}
        total = sum(x["events"] for x in by_shape.values())
        for shape, x in by_shape.items():
            topologies.append(dict(family=family, policy=policy, scope=scope, topology=shape,
                                   events=x["events"], all_shapes=total, disagreements=x["disagreements"],
                                   conditions=len(x["pairs"]), circuits=len(x["inputs"])))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, items in (("first_divergence", rows), ("groups", result), ("drop_topologies", topologies)):
        with (OUT/(name+".csv")).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for x in items for k in x)))
            writer.writeheader()
            writer.writerows(items)
    report = {
        "passed": True, "source": str(SRC), "inputs_sha256": hashes, "raw_sha256_verified": 320,
        "script_sha256": sha(Path(__file__).read_bytes()),
        "범위": "실험 D의 F1에서 KCL과 CKL이 처음 다른 연산을 미룬 공통 상태를 분석했다. 두 정책의 최종 시간은 각각 전체 실행에서 측정했다.",
        "단위": "조건은 회로와 배치의 조합이다. 고유 회로 수는 각 행 안에서만 중복을 제거했다. 한 회로의 두 배치가 서로 다른 행에 들어갈 수 있다.",
        "그래프": "서로 공유한 routing cell이 있으면 간선을 한 개 둔다. 고립된 경로는 후보에서 빠진다. overlap_edges는 두 연산 ID와 공유 셀 수 순이다.",
        "격차": "P3에서 중심의 K에서 두 끝점 중 더 큰 K를 뺀 값이다. 양수이면 중심의 후속 사슬이 두 끝점보다 모두 길다.",
        "실행 분류": "중심 실행과 끝점 하나 실행은 첫 분기 step에서 KCL이 실제로 완료한 연산으로 구분했다. CKL은 P3의 끝점 두 개를 완료했다.",
        "집계": "more_CKL, equal_count, more_KCL과 identical_exec는 최초 분기 step의 완료 수와 ID 집합을 비교한다. 분기 없는 조건은 이 네 열에서 제외했다.",
        "시간": "P1은 CKL의 종료 step 수에서 KCL의 종료 step 수를 뺀 값이다. 음수이면 CKL이 우세하다. 분기 없는 조건도 전체 시간 비교에 포함했다.",
        "사건": "all_drops는 해당 정책 경로 전체, first_drop은 첫 drop, first_divergence는 실제 첫 분기다. disagreements는 같은 후보에서 두 규칙이 서로 다른 ID를 고른 횟수다. 최초 분기 뒤 두 경로의 사건은 서로 대응하지 않는다.",
        "한계": "같은 중심 격차에서 결과가 달랐던 두 사례는 서로 다른 회로다. 한 번의 선택이 전체 시간에 미친 독립 효과는 측정하지 않았다.",
        "검산": "320개 원자료의 해시와 실행을 확인하고 실제 선택의 공통 이력, 첫 분기, 완료 집합과 전체 시간을 D의 결과표와 대조했다.",
        "summary": [x for x in result if x["family"] == "전체"],
    }
    for name, data in (("examples", examples), ("review", report)):
        (OUT/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"Verified {len(pairs)} F1 pairs, {len(examples)} case records. Output: {OUT}")


if __name__ == "__main__":
    main()
