# 실험 B 재현 안내

[분석 보고서](../../../reports/B_experiment_B.md) · [개정 2판](../../../plans/B_magic_supply_v2.md) · [A1 기준](../A/README.md) · [진행 상태](progress.json) · [검산](preservation_check.json)

## 자료의 구성

- [manifest.json](manifest.json)에는 새 F1·F2·F3의 1,584개 비교 조건과 A1에서 가져온 1,056개 조건의 출처가 각각 `cases`와 `reference_links`에 있다. A1은 항등회전을 제거한 입력을 뜻한다. 원본 A0와 A1 파일에 쓰지 않는다.
- [runs.csv](runs.csv)에는 5,280회 정책 실행의 `source`, `manifest_id`, `run_id`, `raw_file`, `raw_sha256` 및 계측값이 있다. `raw_file`은 프로젝트의 `conference/B`에서 시작하는 상대경로다. `source=A1`이면 기준 실행, `source=B`이면 이번 신규 실행이다.
- [summary.csv](summary.csv)에서 한 행은 같은 공급 조건에서 실행한 두 정책의 비교다. [paired_grid.csv](paired_grid.csv)에서는 같은 입력과 배치 한 행에 다섯 조건을 나란히 둔다. 공급 간 공간 동일성은 `spatial_sha256`으로 검사한다. 초기 공급 상태를 포함한 `layout_sha256`은 간격마다 달라진다.
- [supply_contrasts.csv](supply_contrasts.csv)에서 `D`는 congestion 소요 시간에서 criticality 소요 시간을 뺀 값이며 양수이면 criticality가 더 짧다. `delta_vs_f1`은 D−D1, `abs_delta_vs_f1`은 |D|−|D1|이다. [U 대 F1](unlimited_vs_f1.csv)에서도 같은 순서로 U−F1을 썼다. [방향 전이표](unlimited_f1_transition.csv)는 행 U, 열 F1이다.
- [by_supply.csv](by_supply.csv)와 [by_group.csv](by_group.csv)는 쌍 균등 평균과 계열·규모를 균등하게 가중한 평균을 구분한다. `axis`가 다른 행은 같은 관측을 다른 기준으로 묶어 놓은 것이다. [실행 통계](execution_metrics.csv)의 `policy=both`는 양쪽 정책의 합산값이다. 전체 step 비율은 합계의 비율, `mean_run_`은 실행별 값의 산술평균이다.
- [step_metrics.jsonl.gz](step_metrics.jsonl.gz)에서는 `run_id`와 0부터 세는 `step`으로 각 기록을 찾는다. `ready`, `admitted`, `executed`, `dropped`는 순서 있는 연산 ID다. `ports`의 순서는 `executed`와 일치한다. `available_ports`는 tick 직후 포트 목록이다. U에서는 유한 재고·소비·대기 값이 비어 있다. raw의 `schedule`에 있는 step과 operation을 이용해 전체 terminal·정점·간선을 확인할 수 있다.
- [공급 전제 및 잔여 시간](supply_slack.csv)은 유한 공급 실행별 자료다. `remaining_after_block`은 첫 패턴 3개 소비 직후 남은 작업 수다. `pattern_persists`는 뒤에 완전 블록이 있을 때만 정한다. [패턴 집계](block_patterns.csv)와 [나머지별 동률](ties_by_remainder.csv)에서 `positive`는 1과 2를 합한 행이다. `forced_share_pct`의 분모는 해당 모드의 상한 적용 가능 쌍 전체다.
- [분기 유형](split_outcomes.csv)에서 `opportunity`와 `split_type`은 같은 쌍을 각각 후보 선택과 실제 실행으로 분류한다. `t_drop`은 공통 상태에서 최초로 선택이 다른 step이고 `t_exec`은 실제 완료 집합, `t_resource`는 연산별 실제 자원 대응의 첫 차이다. `t_resource_same`은 같은 집합을 실행하면서 자원만 달라진 첫 시각이다. 빈칸은 사건이 없음을 뜻한다. 각 쌍의 `valid`도 함께 확인한다.
- [사례 목록](cases/index.csv)에는 계획서에 지정한 두 사례와 F1·F2 각각의 최대 단축·악화 사례가 있다. 사후 사례는 절대 step 차이가 가장 큰 조건으로 정하고 동률은 pair ID 순서로 처리한다. [F3와 F5의 경로 대조](f3_f5_alignment.csv)는 실험 중 관측된 동률을 설명하기 위해 추가한 탐색 분석이다.

## 실행 명령

`conference/B`에서 기존 [가상환경 지문](manifest.json) 및 [잠금 파일](../../../requirements.lock)과 같은 환경을 사용한다. 입력과 스케줄러가 바뀌면 기준 검사가 중단된다.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH=harvest/src:study
export MPLCONFIGDIR=.mplconfig XDG_CACHE_HOME=.cache
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m pytest -p no:cacheprovider -q study/test_supply_batch.py study/test_supply_metrics.py study/test_policy.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py study/test_supply_analysis.py study/test_identity.py study/test_identity_inventory.py study/test_identity_analysis.py study/test_expanded.py study/test_analysis.py
```

독립 재현은 비어 있는 별도 경로에 생성한다. 최초 freeze에서 보호할 파일을 기록하고, 파일럿을 통과한 뒤 본 실행 명세를 고정한다. 현재 보관된 본 실험에 파일럿을 다시 더하지 않는다.

```sh
export HARVEST_B_OUTPUT=results/followup/replay_B
.venv/bin/python study/supply_batch.py freeze pilot --workers 1 --timeout 480 --budget 1800
.venv/bin/python study/supply_batch.py execute pilot
.venv/bin/python study/supply_pilot.py
.venv/bin/python study/supply_batch.py freeze main --workers 6 --timeout 480 --budget 14400
.venv/bin/python study/supply_batch.py execute main
```

중단 후에는 같은 출력 경로와 환경에서 해당 `execute` 명령만 반복한다. 완료된 raw 해시를 검증하고 빠진 실행부터 재개한다. 실패나 timeout이 있으면 원인을 점검한 뒤 `--retry-failed`를 사용한다. 실제 macOS 본 실행은 명령 앞에 `/usr/bin/caffeinate -i`를 붙였다.

## 분석 명령

기본값은 이 폴더이며, 재현본을 분석할 때는 위의 출력 경로를 유지한다. 기존 배치 분석 시에는 아래 명령이 선택한 경로의 파생 자료를 다시 쓴다. 기준 원자료나 본 실행의 raw는 바꾸지 않는다.

```sh
.venv/bin/python study/supply_analysis.py
.venv/bin/python study/supply_tables.py
.venv/bin/python study/supply_cases.py
.venv/bin/python study/plot_supply.py
.venv/bin/python study/supply_audit.py
```

본 실행과 동시에 분석할 때는 첫 명령에 `--follow`를 추가한다. [실패 목록](failures.csv)에서 완료 여부를 확인한다. 그림과 최종 검산은 이 배치의 전체 유효 조건 수를 확인하도록 설계했다. 실패가 있는 경우 원인 확인 전에는 전체 완료로 판정하지 않는다. [보호 해시](preserved_sha256.json)는 B 착수 시점의 원본과 A 결과를 포함한다.
