# 핵심 근거표

표를 수정하지 않고 확인할 수 있도록 각 실험의 보존 경로를 직접 연결했다. [그림 모음](../figures/README.md)과 [실험별 요약](../experiment_summary.md)을 같이 읽으면 된다.

| 자료 | 해석할 때 주의할 점 |
| --- | --- |
| [A–C 검산표](../../conference/B/reports/B_expanded_v3_checks.csv) | 입력과 배치 조건을 중복 관측한 경우 분모를 구별한다. |
| [B의 공급별 실행 통계](../../conference/B/results/followup/B/execution_metrics.csv) | `policy=both`는 두 정책 합계다. |
| [D의 10개 정책별 완료 시간](../../conference/B/results/followup/D/makespans.csv) | 각 행은 같은 입력에서 출발한 한 조건이다. |
| [E의 첫 분기 관찰](../../conference/B/results/followup/E/d_review/first_divergence.csv) | KCL과 CKL에서 처음 달라진 선택을 조사했다. |
| [F의 신규·기존 표본](../../conference/B/results/followup/F/summary.csv) | `block`, `supply`, `family`와 기준 정책을 맞춘다. |
| [G0·G1 요약](../../conference/B/results/followup/G/summary.csv) · [G2 요약](../../conference/B/results/followup/G2/summary.csv) | 최초 대상과 후속 한 곳을 구분한다. |
| [G2b 예측 방식](../../conference/B/results/followup/G2b/policy_value.csv) | 고정 BC 대비와 항상 A 대비의 단축량이 다르다. |
| [G2c 임계값별 결과](../../conference/B/results/followup/G2c/NEW/threshold.csv) · [인접 구간](../../conference/B/results/followup/G2c/NEW/bands.csv) | D에서 고정한 임계값 0.25를 주 비교로 읽는다. |

## 추가 분석 · 한 step에 몇 번 미뤘는가

[재집계 CSV](defer_frequency.csv) · [산출 코드](defer_frequency.py)

B의 5,280회 보관 실행을 다시 집계했다. `drop1`은 한 개 이상, `drop2`는 같은 step에서 두 개 이상 미룬 step 수다. `drop2`는 `drop1`에 포함된다. `drop_given_reroute_pct`만 재배선을 시도한 step이 분모다. `scope=all`과 계열·폭별 행, 정책별 행과 `both`를 서로 더하지 않는다.

| F1 · 전체 대상 | 총 step | 1회 이상 | 2회 이상 |
| --- | ---: | ---: | ---: |
| Congestion | 80,591 | 32,577 (40.42%) | 2,011 (2.50%) |
| Criticality | 83,702 | 39,767 (47.51%) | 8,073 (9.64%) |

두 정책에서 이후에 도달하는 상태도 달라진다. 이 표만으로 특정 defer의 인과 효과나 P3 발생 수를 정할 수 없다. [이관본](../../02_transfer/README.md)에서 `Data_02_ABC.zip`을 복원한 후 저장소 루트에서 다음 명령으로 비교할 수 있다.

```sh
python 01_feedback/key_results/defer_frequency.py > frequency_check.csv
```
