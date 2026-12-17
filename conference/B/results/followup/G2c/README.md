# G2c 자료와 재현 절차

[계획서 2안](../../../plans/G2c_center_protection_threshold_v2.md) · [결과와 해석](../../../reports/B_experiment_G2c.md) · [코드](../../../experiment_g2c/) · [선행 G2b](../G2b/README.md)

**먼저 볼 자료**　[주 비교](primary.json)의 `full`과 `no_repeat`는 각각 F NEW 전체와 직전의 동일한 두 잎이 연달아 나온 사건을 제외한 표본이다. 임계값은 [D의 선택 기록](D/selection.json)에 있는 하나만 사용했다. [독립 검산](audit.json)에는 원래 완주 기록과 대조한 사건 수, 행동 수와 최대 오차가 있다.

## 파일별 역할

| 경로 | 읽는 법 |
| --- | --- |
| [실행 명세](protocol.json) · [단위 검사](unit_checks.json) | 코드·환경·계획·입력 해시, 허용 원본, 후보, 분할, 결정 기준, 검사 목록 |
| [D 파일럿](pilot/validation.json) · [분할표](D/folds.csv) | 분할 0의 검사 결과와 조건별 검증 분할. 0번은 본 분석에서 한 번만 사용 |
| [계수](D/fits.json) · [검증 행동](D/actions.csv) · [예측 고정](D/oof_lock.json) | 평균·표준편차는 `feature_order` 전체, 계수는 `kept` 순서. 분할별 학습에 쓰지 않은 회로의 행동 |
| [D 선택 고정](D/train_lock.json) · [F NEW 행동 고정](prediction_lock.json) · [채점 고정](score_lock.json) | 이전 단계의 SHA-256과 단계별로 읽은 원본, 생성한 파일들의 해시 |
| [F NEW 행동](NEW/actions.csv) · [채점 후 사건](NEW/events.csv) | 두 파일 모두 `(pair_id,event_id)` 고유. 채점 후 파일에만 정답, 반복 여부, 선택한 행동과 완주 시간·손익을 붙임 |
| [D](D/threshold.csv) · [F NEW](NEW/threshold.csv) · [반복 제외](NEW/no_repeat/threshold.csv) | 임계값별 보호율, 손익, 분해, 비교 가능한 회로와 조건, 동일 행동 후보. D의 값은 교차검증값 |
| [순위 대조](NEW/rank.csv) · [인접 기준](NEW/bands.csv) · [행동 차이](NEW/identical.csv) | 조건별 동일 보호율, 임계값 사이에서 제거한 손익, 15개 후보 쌍의 변경 건수 |
| [기존 기준](NEW/baselines.csv) · [누적 완료 수](NEW/s_details.csv) | 항상 A, 항상 BC, 두 step 누적 완료 수 규칙과 부호별 기여 |
| [조건](NEW/conditions.csv) · [회로](NEW/circuits.csv) · [폭과 배치](NEW/subgroups.csv) · [회로 제외](NEW/leave_one.csv) | 조건별 가중치와 회로별 민감도 추적. 회로 제외 시 남은 39회로를 균등 가중 |
| [표집 인덱스 검증](NEW/draws.csv) · [기존 결과 재현](NEW/reproduction.json) | F NEW, 반복 제외 각각 10,000회. `D_in_sample`은 기존 G2b 적합 재현 전용 |
| [임계값 그림](figures/threshold.png) · [보호율 그림](figures/rank.png) | 점추정치 및 구간은 반올림해 표시. 원정밀도는 대응 CSV에 보관 |

## 열과 단위

- `b`는 A의 예상 단축량이다. `J0,J025,J05,J1,J2,Jinf`는 0, 0.25, 0.5, 1, 2, ∞에서 중심을 보호하면 1이다. G2b의 BC 지시자 `I`와 반대다. `fold=-1`은 F NEW다. `s`는 현재와 다음 step을 합친 BC 쪽의 확정 수 우위다.
- `p`는 조건별 A 선택률의 평균, `raw_p`는 사건 수 기준 비율이다. `mu`는 고정 BC의 A 대비 단축, `G`는 정책의 A 대비 단축, `delta_BC`는 고정 BC 대비 추가 단축이다. 모두 한 곳의 개입당 평균 logical step이며 양수가 개선이다. `S`는 피한 손해, `L`은 포기한 BC 이득의 크기다.
- 고정 BC에서 출발하면 `U + condition_mix + within = delta_BC`다. 전체에 같은 확률을 적용한 무작위 기대값이 `U`, 조건별 보호 건수를 맞춘 무작위 기대값이 `M` 또는 `between`이다.
- 기존 MSNR에서 출발하면 `frequency + allocation + selection = vs_zero`다. `V`는 기존 A 중 모두 같은 확률로 남긴 기대값, `T`는 조건별로 새 규칙의 보호 건수를 맞춰 남긴 기대값이다. `selection_evaluable=0`이면 선택할 수 있는 후보가 없어 선별 효과의 수치상 0을 선별력의 근거로 쓸 수 없다.
- `threshold.csv`의 `oracle`은 실제 조건별 보호 건수를, `rank.csv`의 `oracle`은 모든 조건의 동일 보호율을 고정한 사후 상한이다. `_lo`, `_hi`는 회로 단위 95% 구간이다. 분모가 0인 비율은 빈칸이고 `_valid`는 정의되는 재표집 횟수다.

## 보관본 검산

`conference/B`에서 실행한다. Python 3.12와 NumPy가 필요하다. 아래 검산기는 파일을 쓰지 않고 기존 G0·G2 완주, G2b 자료 및 G2c 결과를 독립적으로 대조해 JSON을 출력한다.

```sh
source experiment_g2c/env.sh
.venv/bin/python -B experiment_g2c/audit.py
```

`manifest.json`의 `sha256`은 `conference/B` 기준 상대 경로다. 목록 자체는 대상에서 제외했다. `lock_id`는 해당 키를 제외한 레코드를 키순으로 정렬하고 공백 없이 JSON 직렬화한 바이트의 SHA-256이다. `parent`는 이전 단계 파일 자체의 SHA-256이다.

## 별도 작업 사본에서 재현

기존 자료와 상대 경로를 유지하고 `results/followup/G2c/`에 산출물이 없는 별도 사본에서 시작한다. 보관본은 건드리지 않는다. 기존 단계가 끝났으면 재실행을 차단한다. 실행 중 오류가 나면 해당 자료와 로그를 보존하고 오류 원인을 확인한다. 분석 기준 또는 코드가 바뀌면 새 명세로 다시 시작한다.

```sh
set -e
source experiment_g2c/env.sh
.venv/bin/python -B experiment_g2c/run_c.py freeze
.venv/bin/python -B experiment_g2c/run_c.py pilot
.venv/bin/python -B experiment_g2c/run_c.py train
.venv/bin/python -B experiment_g2c/run_c.py predict
.venv/bin/python -B experiment_g2c/run_c.py score
.venv/bin/python -B experiment_g2c/run_c.py audit
.venv/bin/python -B experiment_g2c/run_c.py figures
```

`freeze`는 원본 822개와 증빙을 확인하고 단위 검사를 실행한다. `pilot`이 통과해야 `train` 단계가 열리며, `predict`는 D에서 선택을 확정한 뒤에만 동작한다. 이후 `score`가 고정된 행동에 정답을 결합한다. `audit`는 별도 풀이로 검산하고 `figures`는 macOS의 Apple SD Gothic Neo 및 Matplotlib을 사용한다.

분석·검산이 끝난 뒤 사본의 `reports/B_experiment_G2c.md`와 `results/followup/G2c/README.md`를 준비해 `.venv/bin/python -B experiment_g2c/run_c.py finish`로 목록을 만든다. 새 실행의 시간과 잠금 해시는 달라진다. 재현성은 키·행동의 일치와 계획서의 수치 허용오차로 판단한다.
