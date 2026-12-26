"""Compare the numbers in README.md and in the follow-up part of ../README.md with results/summary.json."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
S = json.loads((HERE / "results" / "summary.json").read_text())
OWN, ROOT = (HERE / "README.md").read_text(), (HERE.parent / "README.md").read_text()
known, new, speed = S["known"], S["new"], {m: f"{v['vs_original']:.2f}배" for m, v in S["compile_time"].items()}
speed["D1"] = f"{S['d1_time']:.2f}배"


def pct(part, method, group="all"):
    return f"{part['reduction_pct'][method][group]:.1f}%"


def fewer(other):
    return f"{100 * (1 - new['comparisons'][f'combined / {other}']['ratio']):.1f}%"


gaps = [known["bound_by_family_and_layout"][f][c] for f in ("qaoa", "qft") for c in ("C6", "C9", "R1")]
expected = [
    (OWN, f"| Greedy | {pct(known, 'G-CP')} | {pct(new, 'G-CP')} | {speed['G-CP']} |"),
    (OWN, f"| {pct(known, 'U-M1')} | – | {speed['U-M1']} |"),
    (OWN, f"| {pct(known, 'wide')} | {pct(new, 'wide')} | {speed['U-M1-wide']} |"),
    (OWN, f"| D1 (경로 복구) | {pct(known, 'D1')} | {pct(new, 'D1')} | {speed['D1']} |"),
    (OWN, f"| **{pct(known, 'combined')}** | **{pct(new, 'combined')}** | **{speed['combined']}** |"),
    (OWN, f"D1보다 {fewer('D1')}, 후보를 넓힌 통합 최적화보다 {fewer('wide')}, greedy보다 {fewer('G-CP')} 적었다"),
    (OWN, f"새 회로에서 {pct(new, 'D1+56')}로 같은 수준이 된다"),
    (OWN, f"**{known['at_bound']['combined']}개에서 하한에 도달했다.**"),
    (OWN, f"원본은 {known['at_bound']['B0']}개, greedy는 {known['at_bound']['G-CP']}개였다"),
    (OWN, f"6-port 이상에서 {min(gaps):.0f}~{max(gaps):.0f}%"),
    (OWN, "| " + " | ".join(f"**{v:.1f}%**" if n == 64 else f"{v:.1f}%" for n in (8, 16, 32, 64, 128, 256)
                            for v in [S["settings_reduction_pct"][f"{n}/0/1/4"]]) + " |"),
    (OWN, f"감소율이 {pct(known, 'U-M1')}에서 {pct(known, 'wide')}로 커진다"),
    (OWN, f"통합 최적화({pct(new, 'wide', 'qft')})가 결합안({pct(new, 'combined', 'qft')})보다"),
    (ROOT, f"감소율이 {pct(new, 'G-CP')}에서 **{pct(new, 'combined')}로** 커졌다. Compile time은 원본의 {speed['combined']}로"),
    (ROOT, f"새 회로에서 {pct(new, 'combined')} 감소"),
    (ROOT, f"| Greedy | {pct(new, 'G-CP')} | {speed['G-CP']} |"),
    (ROOT, f"| D1 (경로 복구) | {pct(new, 'D1')} | {speed['D1']} |"),
    (ROOT, f"| 통합 최적화 (후보 port 확대) | {pct(new, 'wide')} | {speed['U-M1-wide']} |"),
    (ROOT, f"| **{pct(new, 'combined')}** | **{speed['combined']}** |"),
    (ROOT, f"**{known['at_bound']['combined']}개에서 최적임이 증명된다.**"),
]
missing = [text for document, text in expected if document.count(text) != 1]
assert not missing, missing
assert known["conditions"] + new["conditions"] == 576
assert known["longer_than_original"]["combined"] == new["longer_than_original"]["combined"] == 0
assert all(known["above_bound_pct"]["combined"][c] < 1 for c in ("C3", "S3", "R15"))
print(f"{len(expected)} statements match results/summary.json")
