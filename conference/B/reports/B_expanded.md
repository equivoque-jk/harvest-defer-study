# Harvest 최종 defer 정책의 확장 실험

2026-12-11 · 6개 benchmark 계열 · 12–40큐비트

**전체 1,056쌍 중 320쌍에서 criticality 우선 정책의 makespan이 짧아졌고, 654쌍은 같았으며, 82쌍은 길어졌다.** 개선율 중앙값은 0%다. 조건별 개선율을 단순 평균하면 +0.85%, 여섯 계열과 여섯 규모에 같은 비중을 두면 +0.45%다. 무제한 공급에서는 528쌍 중 401쌍의 makespan이 달라졌고 제한 공급에서는 한 쌍만 달라졌다.

본 배치 2,112회는 29분 49초에 완료됐다. 실패, timeout, 미완료는 각각 0건이다. 최초 16쌍과 재실행 원자료를 포함해 보존 대상으로 지정한 1,355개 파일의 SHA-256이 모두 일치했다. [배치 상태](../results/expanded/main/progress.json) · [검산 결과](../results/expanded/main/checks.json)

## 1. 연구 질문과 표본

기존 실험은 QFT와 QAOA의 4·10큐비트 회로 네 개를 사용했다. 이번에는 큐비트 수와 회로 계열을 늘리고 같은 계열·규모 안에서 회로 구조가 달라질 때도 결과가 유지되는지 조사했다. [기존 16쌍의 결과](B_results.md)

| Benchmark | 큐비트 수별 입력 | 전체 입력 | 입력을 구분하는 기준 |
| --- | ---: | ---: | --- |
| QFT | 1 | 6 | MQT Bench QFT |
| QAOA | 20 | 120 | 두 layer의 Max-Cut 회로에서 그래프를 새로 생성 |
| Harvest random | 20 | 120 | 깊이를 큐비트 수로 고정하고 게이트와 연결을 새로 추출 |
| CDKM 가산기 | 1 | 6 | MQT Bench full ripple-carry adder |
| VQE-SU2 | 1 | 6 | MQT Bench 기본 EfficientSU2 ansatz |
| QNN | 1 | 6 | MQT Bench의 Z feature map과 RealAmplitudes 회로 |

각 계열을 12·16·20·24·32·40큐비트에서 평가했다. QAOA와 Harvest random에서 생성한 **240개 무작위 인스턴스**와 고정 회로 24개를 합쳐 총 264개 입력이다. QPY 파일, 변환된 DAG, 각 연산의 qubit·Pauli·선행 연산으로 구성한 구조 해시는 각각 264개로 구분됐다. 각 입력을 두 layout과 두 공급 조건에서 반복하므로 1,056개 비교 쌍에는 같은 입력에서 나온 네 관측이 포함된다. [고정 manifest](../results/expanded/main/manifest.json) · [입력 생성기](../study/expanded_inputs.py)

### 실험 설정

- **전처리와 정책**. MQT Bench 회로는 최종 측정을 제거하고 기존 실험의 지원 gate set으로 변환했다. Harvest random은 upstream 생성기의 지원 게이트를 그대로 사용했다. 두 정책 모두 final Clifford를 생략한 PCB 변환 결과를 사용한다. 단위 시간 DAG에서 전체 후속 사슬의 bottom-level을 계산한다. 현재 충돌 중인 성공 route들에서 congestion은 $(c_g,\ell_g)$, criticality는 $(-\kappa_g,c_g,\ell_g)$를 최대화해 defer한다. $c_g$는 현재 overfull인 routing cell 수, $\ell_g$는 route가 차지하는 routing cell 수다. [구현과 기준 실행](../docs/baseline_audit.md)
- **난수**. QAOA 그래프는 $100000+100n+i$, Harvest random은 $200000+100n+i$를 seed로 사용했다. $n$은 큐비트 수, $i$는 0부터 19까지다. MQT의 파라미터 생성 seed는 10, transpiler seed는 17, Python hash seed는 0이다. 스케줄에는 별도의 router seed를 넘기지 않았다.
- **Layout과 공급**. 큐비트 수에 따라 data patch를 각각 4×3, 4×4, 5×4, 6×4, 8×4, 8×5로 배치했다. 기존 compact와 spaced preset 모두 위쪽에 magic port 세 개를 둔다. 제한 공급은 포트마다 초기 재고가 하나 있고, 소비 후 5 timestep 뒤 다시 사용 가능하다. 무제한 공급은 upstream의 무제한 모드를 사용한다.
- **공정성**. 각 쌍에서 QPY, DAG, layout, 초기 mapping과 공급 설정이 같아야 한다. 실행별로 새 회로와 processor, factory를 구성했다. 유효성 검사에서 wire-order 선행 관계, ready·admission, route 연결, cell 용량, 공급 시각, 매 drop의 후보와 점수를 확인했다. [검증 코드](../study/verify_replay.py)
- **선정과 예산**. 1개 worker로 수행한 pilot 16쌍은 모두 완료됐고 11쌍에서 선택이 갈렸다. 32큐비트 QFT의 가장 긴 pilot 실행은 약 51초였고, 해당 프로세스 최대 RSS는 약 362 MB였다. 이후 여섯 계열에 동일한 규모·layout·공급 격자를 적용했다. 40큐비트는 pilot 최대 폭을 넘는 조건으로 포함했다. 본 실험은 worker 6개, 실행당 480초, 전체 8시간 한도이며 pilot과 기존 16쌍은 집계에서 제외한다. [Pilot 측정](../results/expanded/pilot/progress.json) · [실행 방법](../RUNBOOK.md)

## 2. Makespan과 가중 방식

개선율은 $100(L_{\mathrm{cong}}-L_{\mathrm{crit}})/L_{\mathrm{cong}}$이며 양수일 때 criticality가 더 빨리 전체 작업을 마쳤다. 쌍 균등 집계에서는 모든 유효 조건의 비중이 같다. 계열·규모 균등 집계는 각 입력의 조건들을 먼저 평균하고, 같은 계열·큐비트 수에서 입력별 결과를 평균한 뒤 36개 조합에 같은 비중을 둔다. 따라서 무작위 계열에 seed를 여러 개 부여한 영향을 따로 확인할 수 있다.

<!-- weights:begin -->

| 분모와 가중 방식 | 개선 비중 | 동일 비중 | 악화 비중 | 평균 개선율 |
| --- | --- | --- | --- | --- |
| 유효 쌍 균등 | 30.30% | 61.93% | 7.77% | +0.85% |
| 계열·규모 균등 | 18.37% | 68.23% | 13.40% | +0.45% |
| 무제한 공급 · 계열·규모 균등 | 36.67% | 36.53% | 26.81% | +0.91% |
| 제한 공급 · 계열·규모 균등 | 0.07% | 99.93% | 0.00% | +0.0021% |

<!-- weights:end -->

QAOA와 Harvest random은 960쌍으로 전체의 90.9%를 차지한다. 두 계열에서만 309쌍이 개선됐다. 다른 네 계열의 비중을 높여 계열·규모별로 균등하게 집계하면 개선율과 개선 비중이 모두 낮아진다. 두 집계 모두 이번 격자에서 관측한 효과를 나타낸다.

![정책별 logical makespan. 회색 점은 동일하고 대각선 아래는 criticality 개선이다.](expanded_figures/makespan.png)

### 계열별 결과

<!-- family:begin -->

| 조건 | 회로 수 | 유효 쌍/계획 | 개선 | 동일 | 악화 | 선택 분기 | 평균 | 중앙값 | 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CDKM 가산기 | 6 | 24/24 | 0 | 24 | 0 | 0 | 0.00% | 0.00% | 0.00% ~ 0.00% |
| Harvest random | 120 | 480/480 | 137 | 330 | 13 | 397 | +0.80% | 0.00% | -5.56% ~ +13.33% |
| QAOA | 120 | 480/480 | 172 | 255 | 53 | 325 | +1.02% | 0.00% | -3.32% ~ +12.50% |
| QFT | 6 | 24/24 | 6 | 12 | 6 | 12 | +0.89% | 0.00% | -2.04% ~ +7.12% |
| QNN | 6 | 24/24 | 3 | 21 | 0 | 19 | +0.30% | 0.00% | 0.00% ~ +3.60% |
| VQE-SU2 | 6 | 24/24 | 2 | 12 | 10 | 16 | -0.28% | 0.00% | -1.71% ~ +3.16% |

<!-- family:end -->

무제한 공급의 QFT는 12·16·20큐비트에서 두 layout 모두 개선됐지만 24·32·40큐비트에서는 두 layout 모두 악화됐다. VQE-SU2도 무제한 공급 12쌍 중 10쌍이 악화됐다. 반면 CDKM 가산기는 24쌍 전부 최종 drop에 도달하지 않아 두 정책의 선택이 같았다. [계열·공급별 집계](../results/expanded/main/by_family_supply.csv)

![계열과 공급별 유효 쌍 중 개선, 동일, 악화의 구성비](expanded_figures/distribution.png)

### 큐비트 수별 결과

<!-- width:begin -->

| 조건 | 회로 수 | 유효 쌍/계획 | 개선 | 동일 | 악화 | 선택 분기 | 평균 | 중앙값 | 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 12 | 44 | 176/176 | 48 | 126 | 2 | 118 | +1.43% | 0.00% | -5.56% ~ +12.38% |
| 16 | 44 | 176/176 | 57 | 111 | 8 | 126 | +1.51% | 0.00% | -2.70% ~ +12.50% |
| 20 | 44 | 176/176 | 55 | 101 | 20 | 129 | +0.94% | 0.00% | -3.32% ~ +13.33% |
| 24 | 44 | 176/176 | 50 | 107 | 19 | 135 | +0.55% | 0.00% | -3.70% ~ +7.72% |
| 32 | 44 | 176/176 | 54 | 107 | 15 | 129 | +0.33% | 0.00% | -1.67% ~ +3.95% |
| 40 | 44 | 176/176 | 56 | 102 | 18 | 132 | +0.33% | 0.00% | -3.02% ~ +5.17% |

<!-- width:end -->

![큐비트 수와 계열별 평균 개선율. 두 layout의 관측을 함께 반영한다.](expanded_figures/family_width.png)

### Layout과 공급별 결과

<!-- layout:begin -->

| 조건 | 회로 수 | 유효 쌍/계획 | 개선 | 동일 | 악화 | 선택 분기 | 평균 | 중앙값 | 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Compact | 264 | 528/528 | 139 | 333 | 56 | 382 | +0.60% | 0.00% | -5.56% ~ +11.67% |
| Spaced | 264 | 528/528 | 181 | 321 | 26 | 387 | +1.09% | 0.00% | -3.08% ~ +13.33% |

<!-- layout:end -->

<!-- supply:begin -->

| 조건 | 회로 수 | 유효 쌍/계획 | 개선 | 동일 | 악화 | 선택 분기 | 평균 | 중앙값 | 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 제한 공급 | 264 | 528/528 | 1 | 527 | 0 | 253 | +0.0057% | 0.00% | 0.00% ~ +3.03% |
| 무제한 공급 | 264 | 528/528 | 319 | 127 | 82 | 516 | +1.69% | +0.80% | -5.56% ~ +13.33% |

<!-- supply:end -->

[1,056개 조건별 비교표](../results/expanded/main/summary.csv) · [계열·규모·layout·공급별 세부 표](../results/expanded/main/by_family_width_layout_supply.csv)

## 3. 선택 기회와 회로별 편차

두 실행의 이력이 일치하는 동안 최초로 defer 선택이 달라지는 지점을 찾았다. 서로 다른 실행 경로 위의 drop 이벤트는 성능 표본으로 추가하지 않았다.

<!-- opportunities:begin -->

| 공급 | 최종 선택 | 유효 쌍 | 개선 | 동일 | 악화 |
| --- | --- | --- | --- | --- | --- |
| 무제한 공급 | Final drop 없음 | 12 | 0 | 12 | 0 |
| 무제한 공급 | Drop 대상이 항상 같음 | 0 | 0 | 0 | 0 |
| 무제한 공급 | Drop 대상이 한 번 이상 다름 | 516 | 319 | 115 | 82 |
| 제한 공급 | Final drop 없음 | 127 | 0 | 127 | 0 |
| 제한 공급 | Drop 대상이 항상 같음 | 148 | 0 | 148 | 0 |
| 제한 공급 | Drop 대상이 한 번 이상 다름 | 253 | 1 | 252 | 0 |

<!-- opportunities:end -->

제한 공급에서 두 정책이 다른 연산을 선택한 253쌍 중 252쌍은 makespan이 같았다. 이 현상을 점검하기 위해 포트 공급만으로 정해지는 완료 시간의 하한을 계산했다. 연산 $N$개가 각각 magic state 하나를 소비하고, 초기 충전된 포트 세 개가 각자 5 step마다 다시 준비된다. 모든 포트가 준비되는 즉시 소비할 수 있다고 가정하면 step 0, 5, 10, … 에서 각 세 개까지 실행할 수 있다. 따라서 첫 step을 포함한 최소 시간은 다음과 같다.

$$
L_{\mathrm{supply}} = 1 + 5\left\lfloor\frac{N-1}{3}\right\rfloor.
$$

<!-- supply_bound:begin -->

| 정책 | 유효 쌍 | 하한 도달 | +1 step | +2 step | +3 step 이상 |
| --- | --- | --- | --- | --- | --- |
| Congestion | 528 | 162 | 175 | 191 | 0 |
| Criticality | 528 | 162 | 176 | 190 | 0 |

<!-- supply_bound:end -->

두 정책의 제한 공급 스케줄은 모두 이 하한에서 2 step 이내에 끝났다. 이 설정에서는 선택이 갈리더라도 공급 시각을 앞당겨 얻을 수 있는 여지가 작았다. 하한과의 차이는 routing·의존성·admission이 함께 작용한 결과다. [조건별 하한과 실제 편차](../results/expanded/main/supply_slack.csv)

같은 계열·규모 안에서 회로별로 네 조건의 개선율을 평균했다. 아래 표의 양수·0·음수는 그 평균의 부호를 가리킨다. 부호 역전은 같은 입력의 네 조건 중 개선과 악화를 모두 관측한 경우다.

<!-- seeds:begin -->

| 계열 | 큐비트 | 회로 수 | 평균 양수 | 평균 0 | 평균 음수 | 조건별 부호 역전 | 중앙값 | 회로별 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Harvest random | 12 | 20 | 10 | 9 | 1 | 0 | +0.38% | -1.39% ~ +3.45% |
| Harvest random | 16 | 20 | 12 | 7 | 1 | 0 | +0.83% | -1.35% ~ +4.20% |
| Harvest random | 20 | 20 | 18 | 1 | 1 | 0 | +1.11% | -0.42% ~ +6.25% |
| Harvest random | 24 | 20 | 13 | 4 | 3 | 0 | +0.62% | -1.21% ~ +2.28% |
| Harvest random | 32 | 20 | 13 | 6 | 1 | 1 | +0.34% | -0.17% ~ +1.07% |
| Harvest random | 40 | 20 | 15 | 2 | 3 | 1 | +0.21% | -0.31% ~ +1.87% |
| QAOA | 12 | 20 | 18 | 1 | 1 | 0 | +2.15% | -0.28% ~ +5.77% |
| QAOA | 16 | 20 | 19 | 0 | 1 | 3 | +1.92% | -0.39% ~ +5.06% |
| QAOA | 20 | 20 | 9 | 0 | 11 | 2 | -0.23% | -1.00% ~ +1.72% |
| QAOA | 24 | 20 | 15 | 0 | 5 | 8 | +0.75% | -1.37% ~ +2.18% |
| QAOA | 32 | 20 | 19 | 0 | 1 | 9 | +0.43% | -0.25% ~ +1.45% |
| QAOA | 40 | 20 | 13 | 0 | 7 | 7 | +0.50% | -0.89% ~ +1.83% |

<!-- seeds:end -->

QAOA 120개 입력 중 93개는 네 조건 평균이 양수, 26개는 음수, 1개는 0이었다. 같은 입력에서도 조건별로 개선과 악화가 모두 나타난 경우가 29개였다. 특히 20큐비트 QAOA는 20개 중 11개의 평균이 음수였다. Harvest random에서는 120개 중 81개가 양수, 10개가 음수, 29개가 0이었고 2개에서 조건별 부호가 바뀌었다. 회로에 따라 개선 방향이 달라지므로 한 seed에서 얻은 결과를 해당 계열 전체의 효과로 일반화하기 어렵다.

![회로 한 개의 네 조건 평균을 점으로 표시했다. 주황선은 중앙값이다.](expanded_figures/seed_spread.png)

[입력별 결과](../results/expanded/main/by_instance_family_width.csv) · [무작위 인스턴스별 변동 집계](../results/expanded/main/seed_variation.csv)

## 4. 처음으로 선택이 갈린 사례

전체 집계 후 절대 timestep 차이가 가장 큰 개선과 악화, 선택이 달라도 makespan이 같은 사례를 골랐다. 동률은 pair ID 순으로 정했다. 아래의 step과 operation ID는 0부터 시작한다. [공통 상태·후보별 route·후속 실행 시각](../results/expanded/main/case_evidence.json)

### 최대 단축. 40큐비트 QAOA, seed 104015, spaced, 무제한 공급

**793 → 752 step으로 41 step 단축됐다(+5.17%).** Step 1에서 op 1·2·3은 모두 포트 mT1의 입구 cell (1, 1)을 사용했다. 세 후보의 bottom-level은 각각 105·107·106, route 크기는 16·18·8이었다. Congestion은 op 2와 1을 차례로 미뤄 op 3을 실행했다. Criticality는 op 1과 3을 미뤄 op 2를 실행했다.

Op 2는 step 6에서 1로, 후속 op 5는 24에서 11로, op 6은 7에서 3으로 앞당겨졌다. 반대로 op 1은 step 3에서 5로 늦어졌다. 이후 전체 1,050개 연산 중 1,041개의 완료 시각이 달라졌다. 41 step은 최초 분기와 그 뒤 모든 선택이 누적된 차이다. [선택 기록](../results/expanded/main/decisions_improved.jsonl)

### 최대 지연. 40큐비트 QAOA, seed 104008, compact, 무제한 공급

**762 → 785 step으로 23 step 늘었다(−3.02%).** Step 4에서 op 3과 14가 mT1의 입구 cell (1, 1)을 공유했다. 두 후보의 bottom-level은 102와 99, route 크기는 15와 12였다. Congestion은 op 14를, criticality는 op 3을 실행했다. Criticality에서 op 3의 후속 op 5와 8은 각각 5·17 step 일찍 실행됐지만, op 14의 후속 op 25는 6 step 늦었다.

Criticality 경로에서 op 960은 step 765부터 ready였으나 19번 defer된 뒤 step 784에 마지막으로 실행됐다. 이 경로의 전체 drop은 9,614건으로 congestion의 2,672건보다 많았다. 초반에 긴 사슬의 일부를 앞당긴 효과와 후반의 반복적인 지연이 함께 관측됐다. [선택 기록](../results/expanded/main/decisions_worse.jsonl)

### 선택 분기와 같은 완료 시간. 12큐비트 Harvest random, seed 201200, compact, 무제한 공급

두 정책 모두 **21 step**에 끝났다. Step 0에서 congestion은 혼잡 cell 4개에 걸친 op 4를, criticality는 bottom-level이 6인 op 21을 먼저 미뤘다. 그 step에서 실제로 실행한 연산은 각각 {1, 9, 16}과 {0, 4, 16}이었다. 후속 이력에서 29개 중 24개 연산의 실행 시각이 달라졌지만 마지막 op 28은 양쪽 모두 step 20에 실행됐다. [선택 기록](../results/expanded/main/decisions_equal.jsonl)

### 제한 공급에서 유일하게 개선된 사례. 12큐비트 Harvest random, seed 201202, compact

21개 연산에 대한 공급 하한은 31 step이다. Step 10에서 ready인 다섯 연산 중 op 4·7·8이 admission을 통과했다. Congestion은 route 크기가 10인 op 8을, criticality는 bottom-level이 7인 op 4를 미뤘다. Criticality는 step 15에 op 9·10을 함께 실행했고, congestion은 op 9만 실행했다. 최종적으로 congestion은 step 32에 op 20을, criticality는 step 31에 op 17을 마지막으로 실행해 **33 → 32 step**이 됐다. [Congestion 원자료](../results/expanded/main/runs/3ba430088ddad5cba863d08f/attempt-001/raw.json.gz) · [Criticality 원자료](../results/expanded/main/runs/5304a48ea531533b9cd3044b/attempt-001/raw.json.gz)

상대 개선율의 최댓값은 20큐비트 Harvest random의 60 → 52 step(+13.33%), 최솟값은 12큐비트 Harvest random의 18 → 19 step(−5.56%)이다. 초기 makespan이 짧으면 같은 step 차이도 큰 비율로 나타난다.

## 5. 해석 범위와 재현

고정한 포트 수가 3개이므로 큐비트 수를 늘리면 연산 수와 공급·routing 경쟁이 함께 바뀔 수 있다. 이번 비교는 이 구성에서의 PCB logical makespan을 측정한다. 실제 물리 오류율, 초기 magic-state 준비 시간, 생략한 Clifford 비용, layout 최적화의 효과는 별도로 평가해야 한다.

모든 확장 run에는 shadow 비교와 상세 기록을 켰다. 이 결과의 compiler 시간에는 진단 비용과 동시 실행 부하가 들어 있다. 최대 RSS는 재사용한 각 worker가 해당 시점까지 관측한 최댓값이다. 정책별 순수 compiler 시간에 관한 기존 수치는 별도 timing을 수행한 16쌍에만 해당한다.

[실행별 지표](../results/expanded/main/runs.csv) · [실패·timeout 표](../results/expanded/main/failures.csv) · [시도별 압축 원자료](../results/expanded/main/runs) · [보존 및 검산 결과](../results/expanded/main/checks.json) · [분석 코드](../study/analyze_expanded.py)
