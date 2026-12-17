# QAOA·F1 후속 사건 실험 G2 자료 안내

[확정 계획서 2안](../../../plans/G2_qaoa_f1_followup_v2.md) · [결과 보고서](../../../reports/B_experiment_G2.md) · [기존 G0·G1](../G/README.md) · [G2 코드](../../../experiment_g2/)

기존 KCL-P3가 세 경로의 충돌에서 중심 A만 실행하는 시점 중 **각 조건의 두 번째 이후 한 곳**을 골라 그곳에서만 두 잎 B·C를 함께 실행했다. 3,735건 각각은 처음부터 완주한 별도 실행이다. 처음 한 번만 바꾼 결과는 기존 G1에 있다. G2가 한 회로에서 여러 결정을 바꿨을 때의 단축량을 제공하지는 않는다.

## 필요한 파일 찾기

| 확인할 내용 | 파일 |
| --- | --- |
| 실행 전 고정한 입력·코드·환경 | [동결 명세](protocol.json), [대상 명부](targets.csv), [검사 기록](unit_checks.json) |
| 단계별 실행 조건 | [파일럿 명세](pilot/manifest.json), [본 실험 명세](main/manifest.json) |
| 파일럿 통과 근거 | [25회 검증](pilot/validation.json), [기존 실행과의 대조 11건](pilot/matches.csv), [본 실행과의 대조 15건](main/matches.csv) |
| 본 실험의 실행 ID, 성능, 파일 위치 | [실행 목록](main/runs.csv), [현재 실패](main/failures.csv), [이전 시도 중 미완료 기록](main/prior_attempts.csv) |
| 첫 분기 및 완주 판단 | [개입과 분기](main/divergence.csv), [3,735건 검증](main/validation.json) |
| 주 결과와 불확실성 | [통계와 재표집 설정](primary.json), [표본별 요약](summary.csv), [민감도 분석](sensitivity.csv) |
| 모든 사건과 짝 지은 집계 | [3,735건](events.csv), [160조건](conditions.csv), [80회로](circuits.csv) |
| 구간별 대조 | [길이와 혼잡](by_gap.csv), [후속 순서](by_position.csv), [조건별 칸 수](cell_counts.csv), [하위 집단](subgroups.csv) |
| 개입 직후와 승패 | [누적 완료 수 차이](cases/trajectory.csv), [각 시점별 상태](cases/windows.csv), [선행 비율](cases/leads.csv), [최종 승자 교차표](cases/crosstab.csv) |
| 구체적인 사례 | [선정 결과](cases/index.csv), [초기 경로](cases/routes.csv), [사례별 진행](cases/representatives.csv), [사례 요약](cases/summary.json) |
| 전체 증빙 | [독립 검산](audit.json), [기존 자료 보존](preservation_check.json), [산출물 SHA-256 목록](manifest.json) |

### 한 이벤트를 추적하는 방법

1. `events.csv`에서 `seed`, `layout`, `ordinal`로 행을 찾는다. 이전 연구의 조건 식별자 `pair_id`와 단일 사건 식별자 `event_id`를 함께 사용한다. `ordinal`은 개입 후보 순번으로 1부터 세고 `step`과 `idx`는 0부터 센다. `idx`는 전체 drop 순번이다.
2. `baseline_run_id`는 [기존 G0 실행 목록](../G/G0/runs.csv)에서, `alternative_run_id`는 [G2 실행 목록](main/runs.csv)에서 찾는다. `source_run_id`는 원래 F에서의 실행이다. 파일럿의 새 A는 `pilot_baseline_run_id`로 연결한다. 원자료가 있는 `raw_file`은 `conference/B` 기준 상대 경로다.
3. 두 gzip JSON의 `decisions[idx]` 및 `g.first`에서 공통 상태와 경로를 찾는다. 목표에서 A는 두 잎을 차례로 미룬다. BC는 중심을 미룬다. `schedule`은 실제로 확정한 연산이다. 이후 두 실행은 시간별로 대조한다. 서로 다른 수의 연산을 미뤘으므로 이후 drop 순번은 달라질 수 있다.
4. `Y=T_A-T_BC`의 양수는 두 잎 승, 음수는 중심 승이다. `delta_1`, `delta_5`는 해당 시점까지 BC군이 완료한 개수에서 A군의 개수를 뺀 값이다. 종료 뒤에는 누적 개수만 유지한다. 사후 기록은 미래 판단의 입력으로 쓰지 않았다.

### 집계 기준

- `summary.csv`의 `ALL`은 전체이고 `D`, `NEW`, 폭, 배치는 동일한 모집단을 여러 방식으로 나눈 행이다. 이 행들을 다시 합하면 중복된다. 주 평균 `mean_Y`는 회로와 배치를 균등 가중한다. `mean_event_Y`는 모든 사건에 같은 가중치를 준 보조 평균이다. `first_Y`는 G1의 짝 지은 최초 효과다.
- `X`, `Z`는 BC로 한 번 바꾼 경우의 양의 단축량과 손해 절댓값을 각각 0 포함 평균한 값이다. `U`는 두 고정 행동 중 평균적으로 더 빠른 쪽 대비 사후 선택 상한이다. `U_between`은 회로·배치별 최선의 고정 행동을 아는 경우의 이득, `U_within`은 같은 조건 안에서 사건마다 더 빠른 행동을 아는 경우의 추가 이득이다.
- `reversal_rate`는 후속 사건에서 양쪽 승자가 모두 관측된 조건의 비율이다. `p_opposite`는 같은 조건에서 서로 다른 두 사건을 임의로 고르면 반대 승자가 나올 확률이다. 동률을 분모에 포함한다.
- `by_gap.csv`와 `by_position.csv`는 짝이 있는 집단만 남겨 `diff=left_Y-right_Y`를 계산한다. `gap`은 작은 격차에서 큰 격차를 뺀다. `congestion`은 중심의 혼잡 셀 3개 이상에서 2개를 뺀다. `matched_band`는 두 혼잡 수준이 관측된 같은 조건·격차·순서 구간끼리 비교한다. `subgroups.csv`는 해당 구간 자체의 관측치를 집계하므로 짝이 있는 대조와 분모가 다를 수 있다.
- `_lo`와 `_hi`는 4개 층에서 회로를 복원추출한 10,000회 분포의 2.5·97.5 백분위다. 같은 회로의 두 배치와 모든 대상 순번을 함께 유지한다. `no_repeat`는 바로 앞 step과 두 잎이 같은 후속 사건을, `no_known`은 이전 파일럿에서 공개한 step 21 한 건을 제외했다.

## 재현 절차

`conference/B`에서 시작한다. 고정한 환경과 [이전 G 원자료](../G/manifest.json), QPY 입력이 필요하다. 원본 자료는 보존하고 **작업 사본**에서 수행한다. 최종 목록에 기록된 해시는 이 실험 당시의 원본용이다. 실행 시점과 ID, 메모리 측정값이 바뀌면 파일의 해시도 달라진다.

### 결과만 독립 검산할 때

```sh
source experiment_g2/env.sh
.venv/bin/python -B experiment_g2/audit_g2.py --workers 4
```

이 명령은 모든 대안을 원자료에서 읽어 검산하고 `audit.json`을 기록한다. 기존 명세와 대상은 바꾸지 않는다.

### 별도 사본에서 실행 전체를 재현할 때

기존 G2 코드·계획서와 선행 자료는 유지하고 `results/followup/G2/`가 비어 있는 사본을 사용한다. 보존 목록은 G2 확정본과 결과·코드·보고서를 제외한 해당 사본의 입력 자료를 기록한다.

```sh
set -e
source experiment_g2/env.sh
.venv/bin/python -B experiment_g2/preserve_g2.py before
.venv/bin/python -B experiment_g2/test_g2.py
.venv/bin/python -B experiment_g2/run_g2.py freeze
.venv/bin/python -B experiment_g2/run_g2.py start pilot --workers 4
.venv/bin/python -B experiment_g2/validate_g2.py pilot --workers 4
.venv/bin/python -B experiment_g2/run_g2.py start main --workers 6 --timeout 480 --budget 14400
.venv/bin/python -B experiment_g2/validate_g2.py main --workers 6
.venv/bin/python -B experiment_g2/analysis_g2.py
.venv/bin/python -B experiment_g2/windows_g2.py --workers 4
.venv/bin/python -B experiment_g2/audit_g2.py --workers 4
.venv/bin/python -B experiment_g2/render_g2.py
.venv/bin/python -B experiment_g2/preserve_g2.py after
```

실행기는 파일럿의 통과 증명과 원자료 해시가 맞아야 본 실행을 시작한다. 일시 중단이나 timeout은 `run_g2.py resume main`을 사용한다. 예산 소진은 `--additional-budget`으로 추가 초를 지정해 이력을 보존한다. 검증 오류가 생기면 `invalid`의 원인을 확인하고 수정 명세로 해당 구간을 재검증한다. 검증을 마친 뒤에만 다음 단계로 진행한다. `render_g2.py`는 사후 표시 전용이며 수치 집계는 앞에서 동결한 분석기와 검산기가 수행한다.
