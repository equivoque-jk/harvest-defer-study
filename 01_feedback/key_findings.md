# 핵심 발견과 수치 해석

[실험별 요약](experiment_summary.md) · [해석 한계](limitations.md)

## 1. 긴 사슬을 고려할 가치와 최우선으로 둘 가치는 다르다

[실험 D의 10개 정책별 시간표](../conference/B/results/followup/D/makespans.csv)에서 F1을 고르고 계열별 40회로의 두 배치를 균등 평균했다. 표는 **완주 시간**이므로 작을수록 좋다. 모든 열의 단위는 logical step이다.

| D 표본 | L | KL | CL | KCL | CKL |
| --- | ---: | ---: | ---: | ---: | ---: |
| QAOA | 405.2625 | 414.4125 | 377.8125 | 410.0625 | 384.8375 |
| Harvest random | 188.1625 | 185.5125 | 187.1750 | 185.3500 | 184.5375 |

- Harvest random에서 L에 K를 앞세우면 평균 2.65 step 단축된다. 세 정보가 모두 있을 때 CKL은 KCL보다 0.8125 step 빠르다. 사슬 길이는 혼잡도가 같은 후보 중에서 고를 때에도 쓸모가 있었다.
- QAOA에서 L에 C를 앞세우면 27.45 step 단축된다. CL에 K를 최우선으로 넣으면 오히려 32.25 step 늘었다.
- 같은 QAOA의 **F2**에서는 CL과 L이 80조건 모두 같았다. CL이 KCL보다 평균 9.3125 step 빨랐지만 양쪽에서 C를 빼도 격차는 유지됐다. L을 양쪽에서 빼면 오히려 KC가 C보다 6.925 step 빨랐다. 공급 조건과 동점 처리 순서까지 포함해야 정책 이름이 가리는 차이가 드러난다.

![공통 L 기준에 사슬 길이 또는 혼잡 셀 수를 추가한 실험 D](../conference/B/results/followup/D/figures/primary_ko.png)

## 2. P3 교정은 기존 정책 간 격차의 일부를 줄였다

[신규 F1의 결과표](../conference/B/results/followup/F/summary.csv)에서 QAOA 80조건만 보면 KCL 408.5125, KCL-P3 397.5500, CL 377.2250 step이었다. 첫 두 정책의 차이는 10.9625 step이다. KCL과 CL의 원래 격차 31.2875 step 중 약 35%를 줄였고 여전히 20.325 step이 남았다. 후속 상태도 바뀌므로 이 산술 비율을 P3가 원래 격차의 35%를 일으켰다는 인과 추정으로 쓸 수 없다.

![F 실험의 새 회로에서 비교한 여섯 정책](../conference/B/results/followup/F/figures/policy_means.png)

## 3. 중심을 유지할 시점에 대한 정보가 있어도 BC를 앞서지는 못했다

[최초 기회](../conference/B/results/followup/G/summary.csv)에서 BC 전환으로 절약한 F1 전체 136 step 중 125 step이 QAOA에서 나왔다. 이어 [QAOA 후속 한 곳](../conference/B/results/followup/G2/summary.csv)에서도 평균 BC 우세가 관측됐다. 동일 회로에서도 유리한 쪽이 달라졌기 때문에 선택 시점을 예측해 보았다.

[G2b](../conference/B/results/followup/G2b/policy_value.csv)는 각 사건에서 A와 BC를 먼저 고른 복사본을 한 step씩 진행했다. MSNR은 현재 상태(M), 두 step 누적 실행량(S), 새로 준비된 작업(N), 재배선 후 남은 경합(R)으로 완주 시간 차이를 예측한다. [G2c](../conference/B/results/followup/G2c/NEW/threshold.csv)는 이 모형의 기존 점수를 고정하고 A가 유리하다는 예측이 0.25 step을 넘을 때만 보호했다.

| F NEW 1,916건 | 기존 MSNR | G2c |
| --- | ---: | ---: |
| A 선택 수 | 512 | 254 |
| A를 보호한 뒤 A가 빠름 / 동률 / BC가 빠름 | 178 / 133 / 201 | 100 / 62 / 92 |
| 조건별 A 선택률의 평균 | 24.68% | 11.88% |
| 고정 BC 대비 추가 단축 | −0.0813 | −0.0138 |

[BC로 바꾼 258건](../conference/B/results/followup/G2c/NEW/bands.csv)에서 회복한 BC 이득은 +0.1575 step, 포기한 A 이득은 0.0900 step이었다. 차이 +0.0675 step은 **기존 MSNR 대비** 개선이다. 남은 A 선택 중 승리 때 평균 2.69 step을 아끼고 패배 때 평균 3.22 step을 잃었다. 두 평균은 각 결과가 발생한 사건의 가중치로 정규화했다. 손실 크기의 비대칭이 G2d의 동기다.

![가중 보호율과 고정 BC 대비 단축량, D 선택은 0.25로 고정](../conference/B/results/followup/G2c/figures/threshold.png)

F NEW에서는 0.5에서 +0.0176 step으로 평균이 가장 컸다. 구간은 [−0.0105, +0.0467]이고 그 값은 F NEW를 확인한 뒤에 알게 됐다. 보고한 주 기준은 D에서 정한 0.25다.
