# G2b 자료와 재현 절차

[실험 확정 계획](../../../plans/G2b_one_step_lookahead_v2.md) · [결과 보고서](../../../reports/B_experiment_G2b.md) · [실행 코드](../../../experiment_g2b/) · [G 실행본에서 추가한 관측 지점](../../../experiment_g2b/harvest-G2b.patch) · [선행 G2](../G2/README.md)

현재 중심만 남기는 P3가 발생하면 첫 기회를 지나 두 번째부터 같은 상태에서 A와 BC를 각각 계산했다. 두 갈래는 다음 한 step까지 진행한 뒤 버린다. 기준 스케줄러는 그 위치에서 원래대로 A를 실행한다. 선택 규칙의 시간은 앞서 G2에서 실제로 실행한 두 완주 기록을 연결해 구한다. 이 실험으로 반복 개입의 완주 시간을 알 수는 없다.

## 주요 자료

| 질문 | 자료 |
| --- | --- |
| 언제 무엇을 고정했는가? | [계획과 코드 동결](protocol.json), [중립 입력](inputs.json), [테스트](unit_checks.json) |
| 파일럿이 통과했는가? | [파일럿 명세](pilot/manifest.json), [검증](pilot/validation.json), [두 순서의 분기별 결과](pilot/parity.csv) |
| 본선과 복제본이 맞는가? | [본 실행 명세](main/manifest.json), [본 실행 목록](main/runs.csv), [기준·대안 전수 검증](main/validation.json), [사건별 기록](main/parity.csv) |
| 특징 추출 중 무엇을 읽었는가? | [입력 접근 기록](main/access.csv), [특징 고정](main/feature_lock.json), [특징 3,735행](main/features.csv) |
| 계수·입력 수·승패를 어떻게 연결했는가? | [열 분포](feature_report.csv), [D 적합 결과](models/fit.json), [학습 단계 고정](models/train_lock.json), [F NEW 행동](predictions.csv), [예측 고정](prediction_lock.json), [정답 연결](learning/NEW_release.json) |
| 어느 선택이 유리한가? | [요약](summary.json), [선택 방식별 결과](policy_value.csv), [정보를 더하고 뺀 비교](ablation.csv), [조건 안팎의 효과](within.csv), [하위 집단](subgroups.csv) |
| 사례와 비용은 어떠한가? | [선정된 사례](selected_cases.csv), [분기별 상세 기록](cases/), [그림](figures/), [동일 조건별 비용](main/cost.csv) |
| 실험 후 설명용으로 집계한 수치는? | [분기별 관측 총수](branch_totals.csv), [비용 분포와 순서별 요약](cost_summary.csv) |
| 무엇을 검산했는가? | [독립 검산](audit.json), [기존 연구 자료 보존](preservation_check.json), [전체 파일 목록](manifest.json) |

### 식별자와 단위

- `pair_id`는 회로·배치·공급의 조합, `event_id`는 기준 실행에서 특정 사건을 가리킨다. `ordinal`은 중심을 실행할 대상 순번으로 1부터 센다. `step`과 `idx`는 0부터 세는 시각과 누적 drop 순번이다. 가상 다음 시점에서 실제 실행과 대조할 때는 step 내부의 drop 순번으로 맞춘다.
- `OFF`는 기준만 완주한다. `AB`는 A부터, `BA`는 BC부터 가상 검사한다. BA는 파일럿 전용이다. `main/runs.csv`에서 조건의 AB행을 골라 `raw_file`의 gzip JSON을 읽는다. 경로는 모두 `conference/B` 기준이다.
- `previews`의 각 원소에는 첫 drop 직전 상태와 메타데이터, `features`, `arms.A`, `arms.BC`가 있다. `initial`은 다음 시점의 초기 경로, `active`는 재배선 종료 후 첫 drop 전의 성공 경로, `schedule`은 그 시점의 최종 확정이다. `opened`와 `new_committed`는 새로 준비되고 실제로 확정된 연산을 구분한다. [분기별 해시](main/branch_index.csv)를 함께 보관한다.
- `main/parity.csv`의 `reference_id`는 A면 [G0 실행 목록](../G/G0/runs.csv), BC면 [G2 대안 목록](../G2/main/runs.csv)에서 찾는다. 실제 경로를 읽은 검산기는 모형 입력을 만들지 않는다. 기존 원자료에 재배선 이전의 초기 경로 전체는 없다. 초기 경로는 새 기록에서 셀·연결성·충돌과 파일럿의 순서 독립성을 검사했다.
- S는 실행량, N은 새 DAG 활성, R은 재배선 뒤 남은 경합이다. M0은 현재 특징만 쓰며 MSNR은 세 정보를 모두 더한다. MNA는 N에 배선 전 입장 후보 수를 추가한다. MEXT는 MSNR에 초기 경합과 재배선 정보를 추가한다. g0과 g2는 각각 사슬 길이 차이 0과 2 이하에서 BC를 고르는 규칙이다. 소문자 s는 두 step 누적 완료 수에서 BC가 앞설 때만 BC를 고른다.
- `scope=NEW`가 주 평가다. D는 학습, `no_repeat`는 F NEW 중 연속 재등장 사건을 제외한 민감도 분석이다. `G`는 기존 A 대비 단축, `delta_BC`는 고정 BC보다 추가로 절약한 logical step이다. 양수가 개선이다. `ablation.csv`의 `diff`는 왼쪽의 G에서 오른쪽의 G를 뺀 값이다. `_lo`, `_hi`는 회로 단위 10,000회 재표집 구간이다.
- `main/cost.csv`의 OFF, ON, delta와 `time_*`은 초, `ms_per_event`는 밀리초다. ON은 모든 후속 사건에서 두 행동을 검사한다. 진단 정보와 상태 검사를 포함한다. 모형은 별도 프로세스에서 계산하므로 실시간 정책 전체의 비용은 추가 측정이 필요하다.

## 재현

원본은 보존하고 `conference/B` 작업 사본에서 실행한다. 기존 G·G2 동결본, 입력과 가상환경을 유지한다. 문서 그림에는 macOS Apple SD Gothic Neo가 필요하다. 재실행 시간과 ID가 달라질 수 있으므로 [실행 당시의 파일 해시](manifest.json)는 원본 검사용이다.

### 기존 결과 검산

```sh
source experiment_g2b/env.sh
.venv/bin/python -B experiment_g2b/run_b.py check pilot
.venv/bin/python -B experiment_g2b/run_b.py check main
.venv/bin/python -B experiment_g2b/audit_b.py
```

마지막 명령은 사본의 `audit.json`을 다시 기록한다. 분기 전수 대조를 다시 하려면 아래의 `parity_b.py` 명령을 사용한다. 검증 시각까지 해시에 포함되므로 원본의 `pilot/validation.json`을 새 파일로 덮어쓰지 않는다.

### 새로운 사본에서 전체 재현

G2b 코드·계획서와 선행 실험 자료를 유지하고 `results/followup/G2b/`가 비어 있는 사본에서 시작한다. 아래 순서에서 파일럿 통과 증명과 실제 기록이 일치해야 본 실행으로 넘어간다.

```sh
set -e
source experiment_g2b/env.sh
.venv/bin/python -B experiment_g2b/build_b.py
.venv/bin/python -B experiment_g2b/preserve_b.py before
.venv/bin/python -B experiment_g2b/test_b.py
.venv/bin/python -B experiment_g2b/run_b.py freeze
.venv/bin/python -B experiment_g2b/run_b.py start pilot --workers 3
.venv/bin/python -B experiment_g2b/parity_b.py pilot --workers 3
.venv/bin/python -B experiment_g2b/run_b.py check pilot
.venv/bin/python -B experiment_g2b/run_b.py start main --workers 6 --timeout 480 --budget 7200
.venv/bin/python -B experiment_g2b/parity_b.py main --workers 4
.venv/bin/python -B experiment_g2b/run_b.py check main
.venv/bin/python -B experiment_g2b/run_b.py release D
.venv/bin/python -B experiment_g2b/models_b.py train
.venv/bin/python -B experiment_g2b/models_b.py predict
.venv/bin/python -B experiment_g2b/run_b.py release NEW
.venv/bin/python -B experiment_g2b/models_b.py score
.venv/bin/python -B experiment_g2b/audit_b.py
.venv/bin/python -B experiment_g2b/render_b.py
.venv/bin/python -B experiment_g2b/descriptive_b.py
.venv/bin/python -B experiment_g2b/preserve_b.py after
```

일시 중단이나 timeout은 `run_b.py resume main` 등으로 미완료 조건의 두 모드를 묶어 재실행한다. 검증 오류와 예산 증액은 이전 기록을 보존하고 새 명세로 분리한다.

### 제외한 첫 예비 시도

첫 파일럿에서 파일 접근 검사가 새 OFF 출력의 해시 계산을 위한 재열기까지 차단했다. [기록](superseded/01/note.json)과 당시 코드·명세를 보존했다. 그 시도에서는 ON 기록이 없었다. 입력 허용 목록은 유지하고 압축 바이트의 해시를 메모리에서 계산하도록 변경했다. 별도 수집·검산 과정에서 저장 파일을 읽어 해시를 대조한다. 새 명세로 단위 검사와 파일럿 전체를 다시 수행했다. 제외한 시도의 기록은 주 집계와 비용 계산에 포함하지 않았다. `render_b.py`는 동결된 모형과 검산 결과를 그림으로 표시하기 위한 후처리 코드다.
