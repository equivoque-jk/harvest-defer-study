"""Generate an isolated F checkout from D. Only scheduler and packer are patched."""
import difflib
from pathlib import Path

SRC = Path("experiment_d/runtime/harvest")
DST = Path("experiment_f/runtime/harvest")


def replace(s, old, new):
    if s.count(old) != 1:
        raise ValueError(f"D source mismatch at {old!r}")
    return s.replace(old, new)


def patch(path, text):
    if path == "routing/scheduler.py":
        text = replace(text, 'criticalities=None, defer_policy="congestion", observer=None',
                       'criticalities=None, defer_policy="congestion", observer=None, correction_state=None')
        text = replace(text, 'from policy_d import normalize',
                       'from policy_f import normalize\n    correction_state = {"count": 0}')
        text = replace(text, 'ids=ids, criticalities=criticalities, defer_policy=defer_policy, observer=observer,',
                       'ids=ids, criticalities=criticalities, defer_policy=defer_policy, observer=observer,\n            correction_state=correction_state,')
        return replace(text, '        observe_drop=observe_drop,',
                       '        observe_drop=observe_drop,\n        correction_state=correction_state,')
    if path != "layout/engine.py":
        return text
    text = replace(text, '        observe_drop=None,',
                   '        observe_drop=None,\n        correction_state=None,')
    text = replace(text, 'from policy_d import normalize, score_for',
                   '''from policy_f import NEW, normalize, rescue, score_for
        if correction_state is None:
            correction_state = {"count": 0}  # standalone packer call''')
    text = replace(text, '''            if candidates is not None:
                observe_drop({''', '''            # The actual KCL maximum is computed even with observation off.
            shadow = None
            if defer_policy in NEW:
                active = {
                    operation_ids[i]: _routing_nodes_used(routes[i]["sol_nodes"], terminals)
                    for i, terminals in indexed_sets
                    if i not in dropped and routes[i] and routes[i].get("success", False)
                }
                chosen, shadow = rescue(
                    defer_policy, correction_state["count"], len(dropped),
                    operation_ids[best_i], active, criticalities, usage, capacity,
                )
                if chosen != operation_ids[best_i]:
                    best_i = operation_ids.index(chosen)
                    correction_state["count"] += 1

            if candidates is not None:
                observe_drop({
                    **({"shadow": shadow} if shadow is not None else {}),''')
    return text


def build():
    diff = []
    for p in sorted(SRC.rglob("*.py")):
        path = p.relative_to(SRC)
        out = DST / path
        source = p.read_text()
        edited = patch(str(path), source)
        if edited != source:
            diff.extend(difflib.unified_diff(source.splitlines(True), edited.splitlines(True),
                                             fromfile=str(p), tofile=str(out)))
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            if out.read_text() != edited:
                raise ValueError(f"Runtime mismatch: {out}")
        else:
            out.write_text(edited)
    name = Path("experiment_f/harvest-F.patch")
    if name.exists() and name.read_text() != "".join(diff):
        raise ValueError("Existing F patch differs from generated sources")
    if not name.exists():
        name.write_text("".join(diff))


if __name__ == "__main__":
    build()
