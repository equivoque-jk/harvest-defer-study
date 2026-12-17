"""Build the isolated G runtime. Preserve F's KCL-P3 decisions and observer schema."""
from pathlib import Path
import difflib

SOURCE = Path("experiment_f/runtime/harvest")
OUTPUT = Path("experiment_g/runtime/harvest")


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"F source mismatch at {old!r}")
    return text.replace(old,new)


def patch(name,s):
    if name == "routing/scheduler.py":
        return replace(s, "        observe_drop=observe_drop,",
                       "        observe_drop=observe_drop,\n        g_step=time_step,")
    if name != "layout/engine.py":
        return s
    s = replace(s,"        correction_state=None,", "        correction_state=None,\n        g_step=None,")
    s = replace(s, "        from policy_f import NEW, normalize, rescue, score_for",
                "        from policy_f import NEW, normalize, rescue, score_for\n        from policy_g import choose")
    return replace(s, """                if chosen != operation_ids[best_i]:
                    best_i = operation_ids.index(chosen)
                    correction_state["count"] += 1""",
                """                # G has an independent intervention counter. Only actual F rescues
                # count toward correction_state, even when G changes the first drop.
                chosen = choose(g_step, len(dropped), active, operation_ids, routes,
                                shadow, correction_state["count"], chosen, defer_policy)
                if chosen != operation_ids[best_i]:
                    best_i = operation_ids.index(chosen)
                if shadow["fired"]:
                    correction_state["count"] += 1""")


def write_or_verify(path,text):
    if path.exists():
        if path.read_text() != text:
            raise ValueError(f"Generated file mismatch: {path}")
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text)


def build():
    diff = []
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE)
        dest = OUTPUT/name
        source = path.read_text()
        new = patch(str(name),source)
        if source != new:
            diff.extend(difflib.unified_diff(source.splitlines(True),new.splitlines(True),
                                             fromfile=str(path),tofile=str(dest)))
        write_or_verify(dest,new)
    if not diff:
        raise ValueError("Missing F runtime")
    write_or_verify(Path("experiment_g/harvest-G.patch"),"".join(diff))


if __name__ == "__main__":
    build()
