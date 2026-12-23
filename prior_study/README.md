# 선행 실험에서 이어 쓴 자료

선행 실험은 경로가 끝내 겹칠 때 어떤 연산을 미룰지 정하는 규칙을 비교했다. 여기에는 이번 연구의 동기와 설계 근거로 사용한 표 세 개만 남겼다. 전체 보고서, 코드, 원자료는 [v1.0.1-g2c 태그](https://github.com/equivoque-jk/harvest-defer-study/tree/v1.0.1-g2c)와 [배포 자료](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c)에 그대로 있다.

| 파일 | 내용 | 이번 연구에서 쓴 곳 | 당시 보고서 |
| --- | --- | --- | --- |
| `B_supply_runs.csv` | 공급 간격을 바꾼 5,280회 실행 | 공급이 느리면 연산 선택의 차이가 드러나지 않는다는 근거 | [실험 B](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/conference/B/reports/B_experiment_B.md) |
| `C_layout_pairs.csv` | 격자의 가로·세로를 바꾼 630개 비교 | Layout에 따라 우세한 규칙이 바뀐다는 근거 | [실험 C](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/conference/B/reports/B_experiment_C.md) |
| `D_rule_makespans.csv` | 320개 조건에 규칙 10가지를 적용한 총 timestep 수 | 10가지 규칙 중에서 골랐을 때의 상한 | [실험 D](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/conference/B/reports/B_experiment_D.md) |

## 이번 실험과 잇는 법

- `supply`가 `F1`이면 port 3개를 매 timestep 다시 쓸 수 있는 조건이다. `F3`과 `F5`는 각각 3, 5 timestep 뒤에 다시 쓴다.
- `layout`의 `compact`는 이번 실험의 상단 3-port(`C3`), `spaced`는 넓은 간격의 3-port(`S3`)와 같다.
- `D_rule_makespans.csv`에서 원본 HARVEST의 규칙은 `CL` 열이다.
- 두 실험에 공통된 112개 조건에서 원본 HARVEST의 총 timestep 수는 모두 일치했다.

연결 분석은 [link_prior_study.py](../experiment/link_prior_study.py)로 다시 계산할 수 있고, 결과는 [prior_link.json](../experiment/results_v21/prior_link.json)에 있다. 두 실험의 결과를 모두 확인한 뒤 수행한 사후 분석이다.
