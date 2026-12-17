# Harvest의 congestion 기반 defer와 dependency criticality 우선 defer 비교

2026-12-11 · 고정 layout에서의 logical makespan 실험

## 요약

QFT와 QAOA의 4·10큐비트 회로를 두 layout과 두 공급 설정에서 실행했다. **유효한 16쌍 중 3쌍에서 criticality 우선 정책이 개선됐고, 12쌍에서 같았으며, 1쌍에서 악화됐다.** 개선은 3–7 timestep이었고, 악화는 1 timestep이었다. 개선율의 중앙값은 0%이고 범위는 −1.23%에서 +7.22%였다. 최초 defer 선택이 갈린 9쌍 중 5쌍은 완주 시간이 같았다. 제한 공급에서는 8쌍 모두 완주 시간이 같았다. [Pair별 결과](../results/main/summary.csv) · [조건별 집계](../results/main/grouped.csv)

## 1. 비교 대상과 실행 모형

질문은 같은 Harvest 실행 모형에서 **rerouting을 마친 뒤 누구를 defer할지** 바꾸었을 때, 전체 PCB 작업을 마치는 시각이 어떻게 달라지는가이다. Harvest의 negotiated-congestion routing과 magic-state 공급을 사용했다. Wang et al.의 §5.2는 남은 최장 dependency chain을 criticality로 정의하고, 호환 route 집합의 criticality 합과 retained-coordinate 비용을 함께 최적화한다. 여기서는 같은 bottom-level 개념을 Harvest의 최종 greedy drop에 적용한다. [Harvest](https://arxiv.org/abs/2608.03315) · [Wang et al., §5.2](https://arxiv.org/html/2610.30747v1#S5.SS2)

현재 활성 route $g$가 사용하는 routing cell 집합을 $R_g$, 용량 1을 넘은 routing cell 집합을 $O$라 한다. 성공한 활성 route 중 $c_g=|R_g\cap O|>0$인 연산만 후보가 된다. $\ell_g=|R_g|$로 두고 두 정책 모두 사전식 최대 key를 택한다.

| 정책 | Defer key |
| --- | --- |
| Congestion | $(c_g, \ell_g)$ |
| Criticality 우선 | $(-\kappa_g, c_g, \ell_g)$ |

$\kappa_g$는 Litinski PCB 변환 뒤 실제 readiness가 사용하는 DAG에서 $g$부터 시작하는 최장 연산 사슬의 길이다. 각 연산의 가중치는 1이고, 출입력 정점은 제외했다. DAG 전체를 역위상 순서로 한 번 계산한다. 완전 동률이면 기존의 안정적인 terminal-count 순서에서 먼저 나오는 route를 defer한다. Drop마다 usage와 $O$를 갱신한다. 동일한 terminal 집합을 가진 연산도 원래 DAG의 occurrence ID로 대응한다. [구현 패치](../harvest-defer.patch)

기준은 upstream 커밋 `05b260e08f0199a8159219f9678ebd8fb0d55a39`이다. 실제 호출은 `convert_to_PCB → create_dag → process_entire_dag(mode="harvest") → process_dag_with_harvest → steiner_packing_harvest`였다. Rerouting 설정은 4회 한도, $\alpha=2.0$, $\beta=1.5$, stagnation limit 2다. Wire-order readiness, magic-state admission 순서, terminal 할당, route 탐색 및 시간 진행은 upstream 동작을 따른다. 최종 Clifford를 생략하는 upstream 전처리로 생성된 PCB 작업이 비용의 대상이다. [Baseline audit](../docs/baseline_audit.md)

## 2. 입력 선정과 검증

MQT Bench의 QFT와 QAOA를 각각 4·10큐비트에서 생성했다. QFT의 PCB 연산 수는 18·135개, QAOA는 28·112개다. 최종 측정을 제거한 뒤 지원 gate set으로 변환하고 QPY를 보존했다. QAOA 그래프와 파라미터 생성 seed는 10, Qiskit transpiler seed는 17이다. 스케줄에는 router seed가 전달되지 않으며 Python hash seed를 0으로 고정했다. 각 QPY의 단일 인스턴스를 사용했다. [입력 생성기](../study/make_inputs.py) · [QPY 입력](../inputs)

- **Layout**은 기존 fixed-magic-count preset을 사용했다. 4큐비트는 $2\times2$, 10큐비트는 $5\times2$ data patch 배열을 사용한다. `compact`와 `spaced`는 routing cell 간격이 각각 1과 2인 구성이다. 물리적 배치와 ordinal mapping을 manifest에 기록했다.
- **공급**은 모든 조건에서 위쪽 경계의 포트 세 개를 사용했다. `unlimited`는 upstream 무제한 공급을, `limited`는 포트마다 초기 재고 1개와 소비 후 cooldown 5를 사용한다. 제한 공급의 첫 준비 대기는 사전 충전 모형에서 제외된다.
- **Pair**는 입력·DAG·layout·mapping·공급·초기 상태를 공유한다. 각 실행은 새 scheduler, router, factory를 사용했다. Layout을 실행 중 변경하거나 pruning을 적용하지 않았다. [고정 manifest](../manifest.json)

원본과 신규 congestion의 여섯 baseline 조건에서 완료 상태, timestep, route 및 drop 기록이 바이트 단위로 일치했다. E0 검증은 fork/join의 bottom-level, 작은 criticality 우선, 음수 key, 동률 우선순위, 혼잡과 무관한 후보의 배제, 실패 route와 동일 terminal의 ID 대응, 연속 drop 이후 overfull 갱신을 확인했다. 본 실험의 완료 스케줄은 occurrence별 완료, 의존성, route 연결성과 graph edge, routing cell 용량 및 제한 공급 소비를 검사했다. [원본 기록](../results/baseline/original.json) · [Hook 적용 기록](../results/baseline/congestion.json) · [검증 로그](../results/baseline/tests.log)

Pilot은 12쌍 모두 완료했다. 프로세스 시간 중앙값은 1.88초, 최댓값은 2.59초였고 최대 peak RSS는 232.2 MB였다. 상세 JSON은 가장 큰 실행에서 약 2.39 MB였다. Pilot 뒤에 입력 계열·규모·layout·공급의 교차 조합 16개를 고정했다. 성능 방향과 무관하게 모든 조합을 같은 한도에서 실행했다. 본 배치의 run당 timeout은 20초, 전체 예산은 8시간, worker는 1개다. Pilot은 본 결과의 추가 표본으로 합산하지 않았다. [Pilot 원자료](../results/pilot) · [RUNBOOK](../RUNBOOK.md)

## 3. 대표 benchmark 결과

Logical makespan은 step 0부터 마지막 연산을 완료한 step까지의 길이이다. 절대 차이는 $L_{\mathrm{cong}}-L_{\mathrm{crit}}$, 개선율은 $(L_{\mathrm{cong}}-L_{\mathrm{crit}})/L_{\mathrm{cong}}$이다. 진단 32회와 별도 timing 96회가 모두 유효하게 완료됐다. 대표 배치에서 실패·timeout·미완료는 각각 0회였다. 로컬 배치는 약 4분 34초에 끝났다. 최종 집계에서 한 조건을 한 쌍으로 센다. 여러 조건이 같은 회로의 QPY를 공유하므로 독립 회로 표본으로 해석하지 않았다.

<!-- benchmark:begin -->

| 조건 | Congestion | Criticality | 절대 차이 | 최초 분기 시각 |
| --- | --- | --- | --- | --- |
| qft-4-compact-unlimited | 14 | 14 | 0 | 2 |
| qft-4-compact-limited | 28 | 28 | 0 | — |
| qft-4-spaced-unlimited | 12 | 12 | 0 | — |
| qft-4-spaced-limited | 28 | 28 | 0 | — |
| qft-10-compact-unlimited | 97 | 90 | 7 | 2 |
| qft-10-compact-limited | 223 | 223 | 0 | — |
| qft-10-spaced-unlimited | 96 | 90 | 6 | 2 |
| qft-10-spaced-limited | 223 | 223 | 0 | — |
| qaoa-4-compact-unlimited | 14 | 14 | 0 | 1 |
| qaoa-4-compact-limited | 46 | 46 | 0 | — |
| qaoa-4-spaced-unlimited | 14 | 14 | 0 | 2 |
| qaoa-4-spaced-limited | 46 | 46 | 0 | — |
| qaoa-10-compact-unlimited | 81 | 82 | -1 | 2 |
| qaoa-10-compact-limited | 186 | 186 | 0 | 1 |
| qaoa-10-spaced-unlimited | 80 | 77 | 3 | 3 |
| qaoa-10-spaced-limited | 186 | 186 | 0 | 1 |

| 집계 | 유효 쌍 | 개선 | 동일 | 악화 | 선택 분기 | 차이 중앙값 | 차이 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 16 | 3 | 12 | 1 | 9 | 0.0 | -1 ~ 7 |
| qaoa | 8 | 1 | 6 | 1 | 6 | 0.0 | -1 ~ 3 |
| qft | 8 | 2 | 6 | 0 | 3 | 0.0 | 0 ~ 7 |
| medium | 8 | 3 | 4 | 1 | 6 | 0.0 | -1 ~ 7 |
| small | 8 | 0 | 8 | 0 | 3 | 0.0 | 0 ~ 0 |
| compact | 8 | 1 | 6 | 1 | 5 | 0.0 | -1 ~ 7 |
| spaced | 8 | 2 | 6 | 0 | 4 | 0.0 | 0 ~ 6 |
| limited | 8 | 0 | 8 | 0 | 2 | 0.0 | 0 ~ 0 |
| unlimited | 8 | 3 | 4 | 1 | 7 | 0.0 | -1 ~ 7 |

<!-- benchmark:end -->

무제한 공급 8쌍에서 7쌍의 최종 defer 선택이 갈렸고, 4쌍의 makespan이 변했다. 제한 공급 8쌍 가운데 6쌍은 final drop에 도달하지 않았다. 나머지 두 QAOA-10 조건은 서로 다른 연산을 한 번씩 defer하고도 모두 186 timestep에 끝났다. 무제한 공급에서 congestion 경로는 총 375번 drop하고 criticality 경로는 1,050번 drop했다. 한쪽 경로의 여러 drop은 해당 경로의 반복 사건이다. 양쪽 경로가 갈라진 뒤의 drop 수 차이에는 이후 route 충돌과 ready 집합 변화도 포함된다. [실행별 지표](../results/main/runs.csv) · [Drop 기록](../results/main/decisions.jsonl)

![고정 layout별 두 정책의 logical makespan](figures/makespan.png)

![공급 조건과 benchmark 계열별 개선·동일·악화 분포](figures/distribution.png)

## 4. 최초 선택이 갈린 상태

아래 사례는 최대 절대 timestep 개선, 최대 절대 악화, 선택은 달라졌지만 makespan이 같은 조건에서 고른 것이다. 동률은 pair ID 순으로 정했다. 최초 분기 상태는 이전 admission, route 및 실제 선택의 이력과 현재 route·overfull 상태를 포함한 공통 ID로 대조했다. 이후에는 각 정책의 이력을 시간별로 독립해서 읽었다. 기호 $(\kappa,c,|R|)$는 후보의 bottom-level, overfull routing cell 수, 전체 routing cell 수다. [사례 원자료](../results/main/case_evidence.json)

### 개선. QFT-10 compact, 무제한 공급

97 → 90 timestep이다. Step 2에서 두 route가 `mT11`의 입구 cell $(11,1)$을 공유했다. Op 2는 $(32,1,2)$, op 4는 $(33,1,8)$이다. Congestion은 op 4를 defer하고 criticality는 op 2를 defer했다. 그 결과 op 4와 그 후속 op 5가 각각 step 3·5에서 step 2·4로 앞당겨졌다. 반대로 op 2와 그 후속 op 3의 완료는 늦어졌다. 첫 선택 이후 135개 중 123개의 완료 시각이 달라졌고 마지막 op 134는 step 96에서 89로 앞당겨졌다. 첫 분기는 긴 사슬 선행 연산의 보호를 보여준다. 최종 7 timestep 차이에는 분기 이후의 routing과 동시 실행 변화도 포함된다.

### 악화. QAOA-10 compact, 무제한 공급

81 → 82 timestep이다. Step 2에서 op 3의 $(26,1,7)$과 op 5의 $(27,1,12)$가 `mT6`의 입구 cell $(6,1)$을 공유했다. Congestion은 op 5를 defer했고 criticality는 op 3을 defer했다. Criticality에서 op 5와 후속 op 6은 각각 1·2 timestep 앞당겨졌다. 반면 op 3의 후속 op 4는 step 4부터 12까지 연속 defer돼 step 13에 완료됐다. Congestion에서는 op 4가 step 4에 끝났다. 후반에는 leaf인 op 96이 criticality에서 ready가 된 step 74부터 7번 defer돼 step 81에 마지막으로 완료됐다. Congestion에서는 같은 op가 step 69에 완료됐다. 이 실행에서는 짧은 dependency suffix의 route가 반복적으로 밀리며 전체 종료가 1 timestep 늦어졌다.

### 선택 분기와 동일 makespan. QAOA-10 compact, 제한 공급

두 정책 모두 186 timestep이다. Step 1에서 op 1의 $(27,1,9)$와 op 2의 $(28,1,12)$가 서로 다른 magic terminal을 배정받았지만 routing cell $(5,3)$을 공유했다. Congestion은 op 2를, criticality는 op 1을 defer했다. Criticality에서는 후속 op 3과 5가 step 2에 이미 ready였지만 공급 admission을 통과하지 못했다. Step 3과 4는 양쪽 모두 idle이었다. Step 5부터 완료 시각이 다시 같았으며 전체 회로에서 op 1과 2의 실행 순서만 바뀌었다.

## 5. 유효 회로로 만든 작은 진단

- **긴 사슬과 짧은 사슬.** PCB 변환 뒤 두 큐비트 Pauli 연산 op 1에 세 연산이 이어져 $\kappa=4$였고, 단일 큐비트 op 0의 $\kappa$는 1이었다. 최초 혼잡에서 congestion은 7개 cell을 사용하는 op 1을, criticality는 op 0을 defer했다. 공급이 무제한이어도 두 route가 같은 terminal의 입구 cell을 사용했다. 이후에도 병렬 실행이 막혀 둘 다 5 timestep이 들었다.
- **동률 대조.** 후속 사슬을 제거한 회로에서 후보 criticality가 모두 1이었다. 두 정책은 같은 대상을 한 번 defer했고 2 timestep에 끝났다.
- **공급 대조.** 긴 사슬 회로의 한 포트에 cooldown 3을 적용하자 admission 시점에 magic 연산을 한 개씩만 넘겼다. 양쪽에서 final drop이 사라졌고 모두 13 timestep이 들었다.

![작은 회로의 최초 충돌 cell과 두 정책별 연산 시간표](figures/diagnostic.png)

[작은 회로의 QPY](../inputs) · [E1 route 및 공급 trace](../results/diagnostic_design)

**동시 실행을 줄이는 추가 진단.** Pilot 전의 6큐비트 설계 450건에서는 지정한 packing 형태를 찾지 못했다. 대표 배치를 고정한 뒤 8큐비트와 4포트로 확장한 기전 확인에서 그 형태를 관측했다. Step 0에서 op 0·1·5의 $(\kappa,c,|R|)$는 각각 $(1,3,9)$, $(4,5,15)$, $(1,2,18)$이었다. Congestion은 op 1을 drop하여 op 0과 5를 함께 실행했다. Criticality는 op 0을 drop한 뒤 남은 혼잡을 다시 계산해 op 5도 drop했고, op 1만 실행했다. Step 1에서는 자원을 다시 배정해 op 0과 5를 op 1의 후속 op 2와 함께 실행했다. 해당 회로는 5 → 4 timestep이었다. 이 추가 진단은 대표 benchmark 통계에 포함하지 않았다. [초기 탐색 기록](../results/diagnostic_design/trials.json) · [추가 진단 스케줄과 후보](../results/diagnostic_tradeoff)

## 6. Compiler runtime과 한계

Timing은 shadow 비교와 상세 진단을 끈 별도 프로세스에서 조건별로 세 번 실행했다. 측정 구간은 QPY 읽기부터 PCB 변환, DAG·layout·factory 생성, 스케줄 반환까지다. 측정 시 congestion은 bottom-level 계산을 건너뛰고, criticality는 ID 대응과 bottom-level 계산을 포함한다. 스케줄 유효성 검사와 JSON 저장은 측정 뒤에 수행했다. 아래 시간은 조건별 중앙값이다.

<!-- timing:begin -->

| 조건 | 유효 반복 | Congestion (ms) | Criticality (ms) | Criticality − congestion (ms) |
| --- | --- | --- | --- | --- |
| qaoa-10-compact-limited | 3 | 123.50 | 112.82 | -10.68 |
| qaoa-10-compact-unlimited | 3 | 200.30 | 400.26 | +199.96 |
| qaoa-10-spaced-limited | 3 | 122.38 | 139.68 | +17.29 |
| qaoa-10-spaced-unlimited | 3 | 207.77 | 468.40 | +260.62 |
| qaoa-4-compact-limited | 3 | 76.53 | 64.20 | -12.33 |
| qaoa-4-compact-unlimited | 3 | 68.52 | 82.50 | +13.99 |
| qaoa-4-spaced-limited | 3 | 63.75 | 66.31 | +2.57 |
| qaoa-4-spaced-unlimited | 3 | 65.10 | 86.50 | +21.40 |
| qft-10-compact-limited | 3 | 123.38 | 127.79 | +4.41 |
| qft-10-compact-unlimited | 3 | 228.28 | 343.45 | +115.17 |
| qft-10-spaced-limited | 3 | 140.02 | 138.50 | -1.52 |
| qft-10-spaced-unlimited | 3 | 330.75 | 495.71 | +164.96 |
| qft-4-compact-limited | 3 | 65.92 | 67.53 | +1.61 |
| qft-4-compact-unlimited | 3 | 78.28 | 68.12 | -10.16 |
| qft-4-spaced-limited | 3 | 64.40 | 64.36 | -0.04 |
| qft-4-spaced-unlimited | 3 | 69.15 | 54.02 | -15.13 |

<!-- timing:end -->

10큐비트·무제한 공급 네 조건에서 criticality의 compiler 시간 중앙값은 congestion보다 약 115–261 ms 길었다. 예를 들어 QFT-10 compact에서는 makespan이 97에서 90으로 줄면서 compiler 시간은 228에서 343 ms로 늘었다. 이 네 조건의 진단 이력에서는 criticality 실행의 reroute 수가 모두 증가했다. Criticality 스케줄의 별도 진단에서 bottom-level 계산은 0.04–0.15 ms였다. Compiler 시간 차이에는 정책이 만든 다른 routing 이력이 포함된다. 조건별 반복은 세 번이고, 이 측정만으로 구현 자체의 독립 비용이나 통계적 유의성을 추정하지 않았다. [상세 기록을 끈 timing 원자료](../results/main/timing.csv)

- Bottom-level은 PCB wire-order DAG의 단위 길이를 쓴다. Routing과 cooldown은 suffix 길이에 직접 들어가지 않는다.
- 측정 비용은 final Clifford를 생략한 PCB 작업의 logical timestep이다. 물리 syndrome extraction, distillation·cultivation 상세 회로, 실제 물리 큐비트·시간 비용은 이 평가 모형의 밖에 있다.
- 제한 공급은 사전 충전된 세 포트에서 cooldown 하나를 사용했다. `spaced`는 간격과 함께 실제 포트 좌표도 달라지는 layout preset이다. 두 요인의 영향은 이 배치에서 서로 분해하지 않았다.
- 회로는 계열·규모 조합마다 한 인스턴스이다. 집계는 검증한 16개 조건의 기술통계로 한정한다. 선택 분기 하나의 효과와 그 후 달라진 route 경쟁 상태를 정량적으로 분해하려면 별도의 실험이 필요하다.

## 7. 독립 재실행 결과

같은 manifest와 QPY를 사용해 빈 결과 디렉터리에서 pilot 24회와 본 배치 128회를 다시 실행했다. 본 배치는 약 3분 56초에 끝났고, 진단 32회와 timing 96회가 모두 완료됐다. 최초 실행과 재실행의 **16쌍 비교표, 조건별 집계표, 1,429건의 drop 기록과 PNG 도표 3개가 바이트 단위로 일치했다.** 각 배치의 성능 표본은 동일한 16쌍이다. [재실행 진행 기록](../results/replay/main/progress.json) · [비교표](../results/replay/main/summary.csv) · [실행 간 대조 결과](../results/replay/comparison.json)

| 두 정책의 선택 기회 | 조건 수 | 개선 | 동일 | 악화 |
| --- | --- | --- | --- | --- |
| Final drop에 도달하지 않음 | 6 | 0 | 6 | 0 |
| Final drop에서 항상 같은 연산 선택 | 1 | 0 | 1 | 0 |
| 적어도 한 번 다른 연산 선택 | 9 | 3 | 5 | 1 |

같은 makespan을 보인 12쌍 중 5쌍에서는 두 정책의 실행 순서가 달라졌다. 나머지 7쌍 중 6쌍은 제한 공급에서 최종 충돌이 남지 않았고, QFT-4 spaced 무제한 공급 한 쌍은 두 번의 drop에서 모두 같은 연산이 선택됐다. [재실행의 drop 이력](../results/replay/main/decisions.jsonl)

재실행의 진단 스케줄 32개에 포함된 연산 2,344건에 대해 wire 순서에서 의존성과 bottom-level을 복원했다. 각 step에서 ready·admission, 포트별 공급과 routing cell 점유를 확인하고 매 drop에서 후보와 두 정책의 점수를 다시 계산했다. 6개 baseline 조건과 진단 회로 4쌍도 최초 실행과 일치했다. [검증 스크립트](../study/verify_replay.py) · [회귀 테스트 48개](../results/replay/baseline/tests.log)

10큐비트·무제한 공급 네 조건에서 criticality 정책의 compiler 시간 중앙값이 더 길었던 경향도 재현됐다. 조건별 차이는 첫 실행 115–261 ms, 재실행 117–281 ms였다. QFT-10 compact의 재실행에서는 congestion이 227.40 ms, criticality가 344.62 ms였다. 두 배치 모두 조건당 3회의 독립 프로세스 측정으로 각각 중앙값을 구했다. [재실행 timing](../results/replay/main/timing.csv)

실패 처리 점검에서 기존 분석기가 timeout 레코드의 추가 필드를 CSV로 쓰다가 중단되는 오류를 발견했다. 실패 표에 필요한 열을 명시해 수정했고, 별도 점검에서 1초 timeout을 유도한 두 실행은 모두 makespan을 비워 둔 채 기록됐다. 이 점검에서 유효한 성능 비교 쌍은 0개였다. [점검용 실패 표](../results/replay/timeout_fresh/failures.csv) · [점검용 집계](../results/replay/timeout_fresh/summary.json)

## 8. 재현 방법

[RUNBOOK.md](../RUNBOOK.md)에 환경, 원본 대조, 검증, E1, pilot, 본 배치와 집계 명령을 기록했다. [고정 manifest](../manifest.json)에 코드·입력·설정 해시와 버전, [배치 상태](../results/main/progress.json)에 실행 완료와 실패 내역, [실행별 원자료와 로그](../results/main/runs)에 시도별 기록이 있다. [실패·timeout 표](../results/main/failures.csv) · [그림 PDF와 PNG](figures)
