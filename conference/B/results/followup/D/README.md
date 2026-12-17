# 실험 D 실행 및 결과 재현

[2판 계획서](../../../plans/D_defer_ablation_v2.md) · [결과 보고서](../../../reports/B_experiment_D.md) · [D 소스](../../../experiment_d/) · [실험 B 원본](../B/README.md)

## 먼저 볼 자료

- [실행 목록](runs.csv)에서 `pair_id`는 같은 회로·배치·공급을 뜻한다. `run_id`는 각 정책 실행의 고유 ID다. `source=B`인 CL·KCL의 `raw_file`은 B에 있는 원본을 가리키고, D1·D2는 각 단계에서 새로 실행한 파일을 가리킨다. 파일 경로의 기준은 `conference/B/`다.
- [시간표](makespans.csv)는 320조건별 10개 정책의 논리적 완료 시간과 최단 정책을 담는다. [정책별 요약](policy_summary.csv)에서 공동 최단과 단독 최단을 구분한다. 같은 회로를 두 배치와 두 공급에 넣으므로 고유 입력 수는 80개다.
- [직접 비교](contrasts.csv)는 한 조건에서 12개 정보 추가와 2개 우선순위 비교를 담는다. [상호작용](interactions.csv)은 네 맥락의 평균 효과, 2원·3원 상호작용, 우선순위와 기존 우위 분해를 담는다.
- [그룹별 집계](by_group.csv)에서 `stratum=all`, `layout=*`, `width=*`를 고르면 계열과 공급별 대표값을 볼 수 있다. `mean_delta_steps`는 입력별 두 배치를 먼저 평균한 값이다. F2의 5조건과 155조건을 따로 보는 `first_C`, `no_C`에서는 배치 구성이 불균형하므로 `condition_mean_steps`와 `valid`를 함께 읽는다. `*_rate`는 0–1 비율, `*_pct`는 백분율이다.
- [가설별 지표](hypotheses.csv), [K와 C 효과의 교차표](joint_signs.csv), [공급 간 분기 대응](h3a_matched.csv), [L 및 C 제거 전이](h4_transitions.csv), [우선순위 전환](h5_priority.csv), [분기와 시간 동률의 관계](h6_cross.csv)를 함께 본다. H6에서 첫 분기 시 실행 집합이 같은 사건과 최종 동률은 겹칠 수 있다.
- [실행별 trace 요약](trace_runs.csv), [기회와 재채점](opportunities.csv), [정책 쌍별 최초 분기](divergence.csv), [사례 목록](cases/index.csv)에서 원자료까지 추적할 수 있다. `trace/<pair_id>.jsonl.gz`는 정책마다 실행 정보 한 행과 모든 step을 순서대로 보존한다. `schedule_indices`와 `decision_index`는 해당 실행의 원본 `schedule`, `decisions`에서 0부터 센 위치다. 최초 차이가 없는 시각과 분모가 0인 비율은 빈칸이다.
- [회로별 두 배치 대조](circuit_effects.csv)와 [회로별 요약](circuit_summary.csv)은 1회로의 두 배치를 함께 읽기 위한 추가 기술통계다. `opposite`는 두 배치에서 효과의 부호가 반대인 회로 수다. [첫 비교 그림](figures/primary_ko.png)의 평균과 분포는 계획서의 1차 비교를 따른다.
- [F2 진행 전제](f2_progress.csv), [F2 시간 효과 검사](f2_effect_checks.csv), [회귀 검산](regression_checks.csv), [파일럿 검증](pilot/validation.json), [실행별 기록 검증](validation.json), [독립 집계 검산](audit.json), [보존 확인](preservation_check.json)을 구분한다. [실행 단계별 자원](phase_summary.csv)의 시간은 기록과 검증 비용이 포함된 배치 경과 시간이다.

## 부호와 분모

O는 기존 순서, K는 짧은 후속 사슬, C는 혼잡 셀 수, L은 전체 경로 셀 수에 따른 defer다. 정책 ID에서 왼쪽 기준을 먼저 적용한다. 완전 동률에서는 terminal 수 오름차순의 안정 정렬을 따른다.

| 지표 | 시간 차이 | 양수의 의미 |
| --- | --- | --- |
| D1의 `p_to_q` | $T_p-T_q$ | 기준을 추가한 q의 단축 |
| D2의 `P0`, `P1` | $T_{CK}-T_{KC}$, $T_{CKL}-T_{KCL}$ | K를 C보다 우선하면 단축 |
| `B1`, `B0`, `B_noC` | $T_{KCL}-T_{CL}$, $T_{KC}-T_C$, $T_{KL}-T_L$ | K를 제외한 쪽이 단축 |
| `B1_minus_B0` | $(T_C-T_{CL})-(T_{KC}-T_{KCL})$ | L이 CL 쪽으로 상대 격차를 이동시킴 |

D2에서 재채점은 K 우선 실행에서 C 우선으로 바꾼다. 시간 이득은 반대 방향을 양수로 정의했다. `baseline`·`variant`는 재채점 방향이고 `time_reference`·`time_alternative`는 시간 비교 방향이다. `delta_pct`는 `time_reference`의 시간으로 나눈다. `arrow_delta_steps`는 재채점 방향을 따르므로 D2에서 부호가 반대다.

## 환경과 재현 순서

모든 명령은 `conference/B/`에서 실행한다. 실행 당시 [환경 명세](manifest.json)와 [버전 잠금](../../../requirements.lock)을 참조한다. D는 기존 Harvest를 읽어 [이 변경](../../../experiment_d/harvest-D.patch)만 적용한 별도 런타임을 사용한다. [환경 설정](../../../experiment_d/env.sh)은 해시 seed를 0으로 고정하고 수치 라이브러리의 스레드를 각각 하나로 제한한다.

```sh
source experiment_d/env.sh
.venv/bin/python -B experiment_d/build_d.py
.venv/bin/python -B -m pytest -p no:cacheprovider -q experiment_d/test_*.py study/test_policy.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
```

### 저장한 실행에서 표와 그림을 다시 만들 때

다음 명령은 D의 파생 자료를 같은 위치에 다시 쓴다. 스케줄을 새로 실행하지 않는다. 실행기가 바뀌지 않았는지 확인하려면 별도 복사본에서 진행한다.

```sh
.venv/bin/python -B experiment_d/verify_d.py --stage main
.venv/bin/python -B experiment_d/trace_d.py --workers 4
.venv/bin/python -B experiment_d/analysis_d.py
.venv/bin/python -B experiment_d/circuits_d.py
.venv/bin/python -B experiment_d/plot_primary.py
.venv/bin/python -B experiment_d/audit_d.py
.venv/bin/python -B experiment_d/preserve_d.py after
```

검증기는 기존 C의 [원래 방향 그래프](../C/layout_map.json)를 SHA-256으로 확인하고 연결과 용량을 독립적으로 검사한다. 전치 방향 실행은 D의 관측에 들어가지 않는다. 전체 시간·경로·선택 검산은 원본 기록과 각 단계의 명세를 보존해야 재현할 수 있다.

### 새로운 배치를 처음부터 실행할 때

기존 B·C 자료와 Harvest Git 체크아웃, 원본 입력, D 코드가 있고 `results/followup/D/`가 비어 있는 별도 작업 복사본에서 진행한다. 원래 폴더의 manifest와 체크포인트는 덮어쓰지 않는다. 새 실행 명세에는 생성 시각이 포함돼 새 run ID가 발급된다. 스케줄 비교에서는 시각·RSS·실행 ID와 정책 별칭을 제외한다.

```sh
set -e
mkdir -p results/followup/D
.venv/bin/python -B experiment_d/preserve_d.py before
.venv/bin/python -B -m pytest -p no:cacheprovider -q experiment_d/test_policy_d.py study/test_policy.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py > results/followup/D/unit_tests.log
.venv/bin/python -B experiment_d/run_d.py start pilot
.venv/bin/python -B experiment_d/verify_d.py --stage pilot
/usr/bin/caffeinate -i .venv/bin/python -B experiment_d/run_d.py start main --workers 8 --budget 14400
```

그 후 앞의 표·그림 재생성 명령을 실행한다. 파일럿은 단일 worker로 160회, 본 실행은 D1 1,920회와 D2 640회를 순차로 처리한다. 배치 예산은 단계별 상한이며 개별 실행의 제한은 480초다. 본 집계에는 파일럿이 포함되지 않는다.

같은 명세를 재개할 때는 `start` 대신 `execute pilot` 또는 `execute main`을 사용한다. 실패·시간 초과를 조사한 뒤 `--retry-failed`를 선택할 수 있다. 원본 해시 불일치나 무효 스케줄을 발견하면 원인을 확인하고 코드·입력 변경 시에는 별도 명세로 분리한다. `collect main`은 체크포인트에서 실행 목록만 복구한다.
