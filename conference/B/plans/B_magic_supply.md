# 실험 B. Magic-state 공급 간격이 두 defer 정책의 차이에 미치는 영향

2026-12-12 · QUICK 학기 프로젝트 · 실행 전 계획서 2/3  
**순서**　[A 전처리 검증](A_identity_removal.md) → B 공급 조건 → [C 배치 방향](C_layout_orientation.md)

## 1. 연구 질문과 대조군

같은 회로와 layout에서 magic terminal을 다시 쓸 수 있는 간격만 늘리면, 두 정책이 서로 다른 연산을 미루는 빈도와 최종 makespan 차이는 어떻게 변하는가?

[기존 확장 결과](../reports/B_expanded.md)에서 cooldown 5의 528쌍 중 253쌍은 defer 선택이 갈렸고, 그중 252쌍의 makespan이 같았다. 기존 unlimited 모드는 가용 포트 수에 따른 admission 제한과 같은 timestep의 포트 중복 예약 방지까지 해제한다. 따라서 준비 간격의 영향은 **같은 유한 factory를 사용하는 cooldown 1·2·3·5** 사이에서 측정한다.

| 조건 ID | 포트 재사용 규칙 | 역할 |
| --- | --- | --- |
| `F1` | 소비한 포트를 다음 step에 다시 사용 | 준비 간격 비교의 기준 |
| `F2` | 소비한 step에서 2 step 뒤에 재사용 | 포트 수보다 짧은 간격 |
| `F3` | 3 step 뒤에 재사용 | 간격과 포트 수가 같은 경계 |
| `F5` | 5 step 뒤에 재사용 | 기존 제한 공급 설정 |
| `U` | 기존 unlimited 경로 사용 | F1과 비교해 admission·포트 예약 방식까지 달라지는 효과 점검 |

F1에서도 한 step의 magic 연산 수는 가용 포트 수로 제한되고 포트는 한 번씩만 예약된다. U에서는 여러 후보가 같은 포트를 선택할 수 있어 입구 routing cell에서 다시 충돌할 수 있다. U와 F1의 차이는 두 실행 모드의 복합 효과로 기술한다. [Admission과 terminal 선택](../harvest/src/harvest/routing/scheduler.py) · [Factory 구현](../harvest/src/harvest/routing/magic_state_factory.py)

## 2. 고정 조건과 실행 규모

[실험 A의 공통 규칙](A_identity_removal.md)을 적용한다. A1에서 확정한 264개 입력을 사용하며, 각 입력의 정점 순서·DAG·bottom-level, data patch 배열, mapping, compact·spaced preset, 위쪽 포트 3개의 위치, routing 인자를 고정한다. F1·F2·F3·F5는 모두 포트별 초기 재고 1개에서 시작한다. 기존 step 시작 시 tick, 성공한 연산만 consume하는 순서를 따른다.

| 분석 범위 | 계산 | 조건 쌍 |
| --- | --- | ---: |
| 유한 factory의 주 비교 | 264개 회로 × 2개 layout × 4개 간격 | 2,112 |
| U 대조 | 264 × 2 | 528 |
| 전체 관측 | 264 × 2 × 5 | **2,640** |
| A1에서 연결 | U, F5 각 528쌍 | 1,056 |
| 새로 실행 | F1, F2, F3 각 528쌍 | **1,584쌍 · 3,168회** |

A1에서 가져오는 값은 **항등회전 제거 후** 결과다. 원래 1,056쌍의 A0 기록은 전처리 전의 참고 자료로 둔다. 각 조건의 두 정책은 동일한 factory 설정에서 독립적으로 시작한다.

### 입력과 재개 식별자

기존 [입력 생성 코드](../study/expanded_inputs.py)는 양수 cooldown을 모두 `limited`라는 이름으로 기록한다. 확장 시에는 `instance + preprocessing + shape + layout + ports + side + supply_mode + cooldown`을 조건 식별자에 넣어 F1·F2·F3·F5를 구분한다. 정책과 실행 버전까지 포함해 run ID를 만든다.

기존 [실행 코드](../study/experiment.py)의 `layout_sha256`은 초기 공급 정보도 포함한다. **서로 다른 cooldown 사이의 공간 조건**은 `graph_sha256`, patch별 mapping, 포트 이름·좌표·순서로 대조한다. 같은 정책 비교 쌍 안에서는 공급까지 포함한 전체 identity가 일치해야 한다.

## 3. 측정과 분석

### 주 분석

한 입력과 한 layout을 묶어 528개의 비교 단위를 만든다. 각 단위에서 공급 조건 $d$별로 아래 값을 구한다.

$$
D_d=L_{\mathrm{cong},d}-L_{\mathrm{crit},d},\qquad
R_d=100D_d/L_{\mathrm{cong},d}.
$$

- **정책 차이**. F1·F2·F3·F5 각각의 개선·동일·악화 수와 $D_d$, $R_d$의 평균·중앙값·범위를 제시한다. 같은 입력에서 F1과 비교한 $D_d-D_1$과 $|D_d|-|D_1|$을 함께 본다. 평균이 0에 가까워도 개선과 악화가 상쇄됐을 수 있다.
- **선택과 완료**. Final drop 없음, 항상 같은 대상, 첫 drop 차이 발생으로 구분한다. 분기한 경우 첫 실제 실행 집합 차이와 최종 makespan 차이를 추가로 기록한다. 선택 차이가 생길 기회가 줄었는지, 선택은 갈렸지만 효과가 사라졌는지 구분한다.
- **공급과 충돌**. Ready·admitted 수, admission에서 제외된 연산 수의 step별 합, idle step, 포트별 소비 시각, reroute·drop 횟수, 동일 연산의 반복 defer를 기록한다. U에서는 최초 분기에서 두 정책이 지목한 연산이 같은 포트를 배정받았는지도 확인한다.
- **집계 단위**. 조건별로 양쪽이 완주한 쌍을 집계한다. F1 대비 차이는 양쪽 조건의 정책 네 실행이 모두 유효한 경우에만 계산한다. 네 간격의 연속 추이를 그릴 때는 전 구간에서 유효한 입력·layout만 사용하고 누락 수를 표시한다.

### 공급 하한과 정책 선택권

모든 연산이 준비된 상태 하나를 소비하고 포트 3개가 처음부터 준비돼 있을 때, $N>0$개 연산에 대한 공급 하한은 다음과 같다.

$$
L_{\mathrm{supply}}(N,d)=1+d\left\lfloor\frac{N-1}{3}\right\rfloor.
$$

각 정책에서 실제 $L-L_{\mathrm{supply}}$를 기록한다. 이 여유에는 의존성, admission과 routing의 영향이 함께 포함된다.

**추가 검증할 가설**은 $d\ge 3$이고 남은 작업과 가용 포트가 있을 때 매 step 최소 한 연산을 완료하는 조건에서 다음 부등식이 성립한다는 것이다.

$$
0\le L-L_{\mathrm{supply}}\le (N-1)\bmod 3.
$$

F3·F5에서는 매 step의 가용 포트와 완료 수로 위 전제를 검증한다. 완료 순서상 $k$번째 연산의 0-based 실행 시각을 $t_k$라 두고, 연속 세 연산이 $jd,jd+1,jd+2$에 실행되는 첫 블록 $(k=3j+1,3j+2,3j+3)$을 찾는다. 그 이후에도 같은 간격 패턴이 지속되는지, 남은 연산이 있었는지, 추가 drop이 있었는지 센다. 마지막 블록에서 처음 나타난 경우와 이후 작업이 충분히 남은 경우를 구분한다. 부등식에 어긋나면 해당 입력과 trace를 보존하고 가정·구현·유도 과정을 점검한다. F1·F2에는 위 상한을 적용하지 않는다.

## 4. 진행 순서와 검증 기준

1. **단위 검증**. 포트를 step 0에 소비하면 step $d$부터 재사용 가능한지, 같은 step에 두 번 소비되지 않는지 확인한다. 실패하거나 drop된 연산은 소비량에 포함되지 않아야 한다. F1의 동시 admission은 최대 3개다.
2. **Pilot**. QFT 12·16·24q, Harvest random 12q seed 201202, QAOA 12q seed 101200을 두 layout과 다섯 공급 조건에서 대조한다. 기존 탐색의 QFT 16q compact에서는 U에서 262 → 250, F1에서 155 → 163 step이었다. 이 수치는 재검증할 관찰값이다.
3. **본 실행**. A1의 기준 관측을 연결하고 F1·F2·F3 manifest를 고정한다. 전체 예산의 잔여 시간과 pilot 비용으로 worker 수·timeout을 정한다. 코드·입력 해시, 완료 검증, checkpoint와 재개 방식은 [공통 규칙](A_identity_removal.md)을 따른다.
4. **해석**. F1에서 F5로 갈수록 효과가 줄어드는지, 특정 회로에서 반대로 변화하는지 모두 보고한다. U와 F1 사이의 방향 전환은 별도 표에 둔다. F5에서 과거에 유일한 개선을 보였던 12q seed 201202의 포트별 소비와 후속 실행 시각을 다시 대조한다.

## 5. 완료 기준과 보고서 반영

- 528개 입력·layout에 각각 U·F1·F2·F3·F5가 하나씩 연결되고, 총 2,640개 조건의 출처와 완료 상태가 확인된다.
- `results/followup/B/`에 `manifest.json`, `runs.csv`, `summary.csv`, `supply_contrasts.csv`, `supply_slack.csv`, `failures.csv` 및 사례 trace를 보존한다. 신규와 연결된 run을 구분한다.
- 보고서에는 유한 factory의 cooldown별 정책 차이, U와 F1 비교표, 공급 하한과의 거리, 첫 실제 분기와 완료 시간의 관계를 넣는다. 그래프에서 U는 범주형 대조로 표시한다.
- [실험 C](C_layout_orientation.md)에 넘길 기준 관측은 U·F1·F5의 원래 방향 결과다.
