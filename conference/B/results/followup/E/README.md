# 실험 E 자료와 재현 순서

2026-12-15 · [결과 보고서](../../../reports/B_experiment_E.md) · [개정 계획서](../../../plans/E_controlled_circuits_v2.md) · [E0 이후 고정한 기준](e0/screen_rules.md) · [실행 코드](../../../experiment_e/)

## 먼저 볼 자료

- [summary.csv](summary.csv)는 48개 집계행이다. `variant_wins`는 오른쪽 정책이 더 빠른 조건 수다. `mean_Tbase_minus_Tvariant`는 기준 시간에서 오른쪽 정책의 시간을 뺀 조건별 평균이다. P0은 CK → KC, P1은 CKL → KCL이므로 양수가 K 우선의 이득이다. E1s 전체에는 제3 사슬의 물리적 경합도 들어간다. 여유만 비교할 때는 [E1 짝별 자료](e1/contrasts.csv)에서 `block=E1s`와 `strict=1`을 함께 적용한다.
- [makespans.csv](makespans.csv)는 2,148조건의 정책별 완료 시간이다. 빈 칸은 해당 블록에서 쓰지 않은 정책이다. [runs.csv](runs.csv)의 8,736행은 조건별 정책 실행이다. [failures.csv](failures.csv)에는 헤더만 있다. 파일럿 60회는 [별도 목록](pilot/runs.csv)에 있다.
- [matched_supports.csv](matched_supports.csv)에서 같은 머리와 사슬 길이로 구성한 병렬·직렬 회로의 wire를 비교할 수 있다. `center`는 배열에서 0부터 센 중심의 위치다. [대응 결과](e3_tail/matched.csv)의 `parallel_id`, `serial_id`를 `pair_id`로 조회하면 된다. [스케줄 그림](e3_tail/timeline.png)의 [원자료](e3_tail/timeline.csv)에는 `run_id`와 원래 연산 ID가 있다.
- `pair_id`는 한 입력·배치·공급, `run_id`는 한 실행, `template`은 E0의 머리 배치다. `repeat=-1`은 머리 지지집합을 끝까지 반복한다는 뜻이다. `gap`은 E1에서 A와 B, E3에서 중심과 더 긴 잎의 길이 차이다. `first_drop`은 최초에 미룬 연산 ID이며 `first_commit`은 같은 step에 최종 실행된 ID 목록이다. 이 두 값은 한 번의 선택과 그 뒤의 추가 선택을 구분한다.
- `raw_file`과 JSON 안의 파일 경로는 모두 `conference/B` 기준이다. gzip을 풀면 `operations`, `criticalities`, `admission`, `packing`, `decisions`, `schedule`에서 DAG와 실제 경로, 예약, drop 이력과 완료 기록을 볼 수 있다. `grid.json`의 `roles`로 사슬과 연산 ID를 연결한다. ID 연속성을 가정하지 않는다.

## 자료 구성

| 경로 | 내용 |
| --- | --- |
| [d_review](d_review/review.json) | 기존 D의 F1 원자료 320회 재분류. 첫 분기를 E의 가설 선정에 사용 |
| [e0](e0/trials.csv) | 머리 8,072개 제안, [채택한 60개](e0/selected.json), [PCB 순서 검사](e0/pcb_order_checks.csv), [입력별 적합성](e0/eligibility.csv) |
| [tail_screen](tail_screen/coverage.json) | 꼬리 3,600개에 대한 100,800개 순서 검사. 캐시 사용 후 머리 확인을 포함한 실제 배선 호출 53,820회 |
| [grid.json](grid.json) · [manifest.json](manifest.json) | QPY와 변환 후 DAG·배치 해시, 역할, 정책 배정, 입력 및 실행 동결 기록 |
| [e1](e1/validation.json) | 두 사슬 및 제3 사슬 대조, 실제 병렬·직렬 분류, 역할 교환, L 민감도 |
| [e2](e2/checks.json) | 혼잡 셀 수·상대 수의 독립 재채점, [배치별 최초 선택과 시간](e2/templates.csv), [사례](e2/examples.json) |
| [e3](e3/cells.csv) | 112개 공급·비교·길이 차이·반복 길이 조합, [사슬별 시각](e3/traces.csv) |
| [e3_tail](e3_tail/summary.json) | 두 잎의 후속 경로 대조. [실측 조건](e3_tail/cases.csv), [전제 이탈](e3_tail/departures.csv), [비교](e3_tail/comparisons.csv) |
| [검증](validation.json) · [교차 검산](audit.json) · [보존](preservation_check.json) | 원자료 독립 검사, 실행과 집계 일치, 기존 파일 SHA-256 대조 |

E3t에서 `exact`는 28개 순서 전부, `pcb`는 세 가지 길이에 맞는 PCB 순서 전부, `ordered`는 머리 순서를 이어받은 8개 조합, `near`는 근사 후보를 뜻한다. 이 순서대로 같은 배치와 제안 번호를 한 번만 실행했다. 예를 들어 PCB 순서에서 병렬 후보를 얻은 12배치 중 1개의 대표 후보가 `exact`에 포함되어 `pcb_parallel` 집계에는 11개가 남는다. 같은 배치에서 서로 다른 제안이 들어갈 수 있다. 선별 등급은 실제 실행 후 판정한 `strict`와 구별한다.

## 저장한 실험 재검증

모든 명령은 `conference/B`에서 실행한다. 기록된 환경은 macOS arm64, Python 3.12.13, Qiskit 2.3.1이다. [잠금 파일](../../../requirements.lock)과 [실행 환경 기록](manifest.json)을 참고한다. 일부 그림은 macOS의 Apple SD Gothic Neo 글꼴을 쓴다. 아래 명령은 기존 스케줄을 읽어 검증·집계 파일과 그림을 재생성한다.

```sh
source experiment_e/env.sh
.venv/bin/python -B experiment_e/run_e.py validate pilot
.venv/bin/python -B experiment_e/run_e.py validate main
.venv/bin/python -B experiment_e/e1_analysis.py
.venv/bin/python -B experiment_e/e2_analysis.py
.venv/bin/python -B experiment_e/e3_analysis.py
.venv/bin/python -B experiment_e/e3_tail_analysis.py
.venv/bin/python -B experiment_e/audit_e.py
.venv/bin/python -B experiment_e/preserve_e.py after
```

[검사 86개](tests.log)를 다시 실행하는 명령은 다음과 같다.

```sh
source experiment_e/env.sh
.venv/bin/python -B -m pytest -p no:cacheprovider -q experiment_e/test_verify_e.py experiment_d/test_policy_d.py study/test_policy.py
```

## 전체 실험을 새로 생성할 때

별도 작업 사본에 기존 D 결과와 실행본, E 코드, 계획서와 `results/followup/E/e0/screen_rules.md`를 준비한다. 이 사본의 E 결과 폴더에는 해당 명세만 둔다. 기존 보관본의 동결 기록과 실행은 유지한다. N을 추가한 [패치](../../../experiment_e/harvest-E.patch)는 D와 분리한 E 실행본에만 적용된다. 두 명령에서 괄호 안에 D 환경을 불러와 원래의 배선기와 파일럿 대조에 사용한다.

```sh
source experiment_e/env.sh
.venv/bin/python -B experiment_e/preserve_e.py before
.venv/bin/python -B experiment_e/d_review.py
.venv/bin/python -B experiment_e/build_e.py
.venv/bin/python -B experiment_e/screen_e.py
(source experiment_d/env.sh && .venv/bin/python -B experiment_e/tail_screen.py --workers 6)
.venv/bin/python -B experiment_e/pcb_screen.py
.venv/bin/python -B experiment_e/grid_e.py
.venv/bin/python -B experiment_e/run_e.py start pilot
(source experiment_d/env.sh && .venv/bin/python -B experiment_e/run_e.py reference pilot)
.venv/bin/python -B experiment_e/run_e.py validate pilot
.venv/bin/python -B experiment_e/run_e.py start main --workers 6
```

이후 위의 재검증 명령을 실행한다. 중단된 본 실행은 같은 환경과 해시를 유지한 상태에서 `.venv/bin/python -B experiment_e/run_e.py resume main`으로 재개한다. 이번 기록에는 재시도가 없다. 동결 시각, 실행 ID, 압축 원자료와 시스템 시간은 새 실행에서 달라질 수 있다. 재현성 비교에는 `pair_id`, 정책, 변환 후 DAG, 초기 경로 서명, 선택과 실제 완료 스케줄을 쓴다. 분석용 교차 검산은 이번 2,148조건 및 최초 시도 전수 성공 기준을 검사한다.
