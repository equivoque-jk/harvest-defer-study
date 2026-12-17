# B 연구 실행 계획서: Harvest의 congestion 기반 defer와 criticality 우선 defer 비교

작성일: 2026-12-11 (Asia/Seoul)  
목표 마감: 2026-12-28  
문서 상태: 구현·실험 전 실행 명세. 성능 결과는 아직 없음.  
대상: 로컬 Codex에서 작업하는 구현자와 연구 검토자.

## 0. 첫 실행에서 알아야 할 것

**목표:** 동일한 Harvest 실행 모형에서 충돌 후 defer 기준만 바꾸어, dependency criticality가 실행시간에 미치는 효과와 실패 조건을 분석한다.

**사용자가 확정한 결정**

| 항목 | 확정 내용 |
|---|---|
| 정책 | 기존 congestion 기반, criticality 우선의 두 정책 |
| 범위 | 비교·분석. 새 자원 예측 정책이나 통합 최적화 개발은 후속 |
| Criticality DAG | PCB 변환 후 실제 Harvest readiness가 사용하는 operation DAG |
| 의존성 | 기존 wire-order 의존성 유지 |
| Criticality | 고정 operation duration의 bottom-level. 기존 단위 timestep 모형이면 정점당 1 |
| 주 지표 | 각 pair의 동일한 고정 layout에서 전체 연산 완료까지의 makespan |
| 입력 | 기존 지원 benchmark와 유효한 작은 진단용 회로 |
| 공급 | 결정적인 magic-state 공급. 충분한 조건과 제한된 조건 비교 |
| 계산 | 로컬에서 야간 배치 실행 가능 |
| 문서 | Markdown 우선. 결과 확정 후 LaTeX 변환 가능. PPT는 후속 |
| 모델 운용 | Sol Medium 기본, 핵심 구현은 Sol High, 제한된 검토에 Astra High. Ultra 상시 사용 안 함 |

로컬 작업 위치:

~~~text
/Users/gwaec/Desktop/고려대학교/QUICK/2026/26-2/FTQC_Compilation_Project/conference/B
~~~

이 문서 작성 환경에서는 위 Mac 디렉터리를 열거나 변경하지 않았다. 아래 공개 코드 확인 사항과 실제 로컬 checkout 상태를 구분한다.

작업자는 상위 및 현재 디렉터리의 AGENTS.md를 읽고 기존 변경을 보존한다. 경로가 안 보이면 한글 NFC/NFD 차이와 부모 경로를 먼저 확인한다. 이미 있는 저장소를 초기화하거나 reset하지 않는다. 대상이 빈 프로젝트 폴더라면 공식 upstream을 별도 하위 디렉터리에 가져오는 등 기존 작업과 충돌하지 않는 구성을 택하고 기록한다.

**진행 원칙:** 필요한 재현·구현·실험·분석을 아래 단계에 따라 진행한다. 통상적인 구현 선택은 문서의 기본값으로 해결하고 매 단계 사용자 승인을 요구하지 않는다. 별도 모델 검토를 위해 작업을 나눌 때는 완료 상태와 다음 명령을 남긴다.

## 1. 연구 질문과 주장 범위

### 1.1 주 질문

> 동일한 Harvest operation DAG, layout, mapping, 공급 모형에서 기존 congestion 기반 defer와 bottom-level criticality 우선 defer는 언제 다른 결정을 내리며, 그 차이는 어떤 조건에서 makespan을 개선·악화·유지하는가?

하위 질문:

1. 두 정책이 실제로 다른 defer 대상을 고르는 기회는 얼마나 있는가?
2. 차이가 발생할 때 후속 dependency chain, 현재 routing 충돌, magic-state 가용성은 어떻게 얽히는가?
3. 현재 동시 실행을 많이 보존하는 결정과 긴 후속 사슬을 보호하는 결정이 어떤 결과를 만드는가?
4. 결과를 기존 DAG·시간·자원 모형 안에서 어디까지 일반화할 수 있는가?

### 1.2 문헌과의 관계

Demand-Driven Routing Space for Lattice-Surgery Compilation은 TDG의 longest remaining chain으로 criticality를 정의하고, 호환 가능한 route들의 criticality 합과 retained-coordinate 비용을 함께 고려한다 [R2, §5.2, 식 (6)–(7)]. 이번 정책은 그 전체 알고리즘을 재현하지 않는다.

이번 비교는 **기존 bottom-level 정보를 Harvest의 최종 greedy-drop 판단에 넣었을 때의 국소적인 효과를 분리하는 실험**이다. Criticality 도입 자체의 최초성, 해당 선행연구 전체보다 우수하다는 주장, 전역 최적성은 목표가 아니다. 실제 Harvest 적용 결과와 실패 양상을 재현 가능하게 설명하는 것이 산출물이다.

### 1.3 이번에 고정하는 범위

- 초기 placement, routing 방법, rerouting 순서, 공급 할당 순서를 기존 설정대로 유지한다.
- DAG 의존성 완화, commutation 최적화, resource-order 간선 추가를 하지 않는다.
- 후보별 suffix rollout, 최적 스케줄 oracle, 새 weighted priority를 추가하지 않는다.
- T/S/W 통합, A·D 주제, pruning 개선은 현재 구현에 포함하지 않는다.
- 확률적 cultivation 실패 모형은 본 실험의 필수 조건으로 넣지 않는다.
- 개선·악화·무차이 모두 기록하며, 개선을 보이기 위해 정책이나 benchmark를 사후 변경하지 않는다.

이는 실험 변수의 정의이며, 기존 구현의 명백한 실행 오류를 방치하라는 뜻은 아니다. 공통 수정이 필요하면 별도 변경으로 기록하고 양쪽 정책에 적용한 뒤 baseline 일치 검증을 다시 수행한다.

## 2. 코드 확인과 baseline 고정 — 작업 P0

### 2.1 확인한 공개 구현

Upstream: https://github.com/jannikpflieger/harvest_magic_state  
참조 commit: 05b260e08f0199a8159219f9678ebd8fb0d55a39

이 commit은 문서 작성 시 확인한 참고 기준이다. 사용자의 로컬 checkout과 같다고 가정하지 않는다. 로컬 구현이 다르면 변경점과 실행 경로를 먼저 조사해 보고한다.

| 경로 | 확인 또는 점검할 역할 |
|---|---|
| src/harvest/compilation/pauli_block_conversion.py | convert_to_PCB, create_dag |
| src/harvest/evaluation/benchmark_runner.py | 입력 회로에서 PCB·DAG로 가는 실제 경로 |
| src/harvest/routing/scheduler.py | get_ready_nodes, process_dag_with_harvest, _process_time_step_with_harvest |
| src/harvest/layout/engine.py | steiner_packing_harvest의 final conflict resolution |
| src/harvest/routing/processor.py | 실제 mode dispatch 및 scheduler metadata |
| src/harvest/routing/magic_state_factory.py | 결정적 cooldown과 초기 재고 |
| src/harvest/layout/pruner.py | 사후 footprint 정리 |
| src/harvest/evaluation/metrics.py | 기존 통계의 의미와 새 측정치 대응 |

실행 경로에서 사용하는 실제 인자를 기록한다. 예를 들어 참조 commit의 packer 함수 기본값과 scheduler가 전달하는 max_iters, alpha 등은 서로 다를 수 있다. 함수 기본값만 읽어 실험 설정을 추정하지 않는다.

CLI의 이름이나 기본 mode만 믿지 않고 **실제로 process_dag_with_harvest와 steiner_packing_harvest를 호출했는지** 확인한다. 필요하면 기존 Python API를 호출하는 작은 study runner를 만든다. 다른 router를 Harvest라는 이름으로 보고하지 않는다.

### 2.2 Baseline audit에 기록할 항목

- checkout commit, 로컬 수정 상태, Python 및 핵심 의존성 버전, OS·CPU·RAM
- 실제 실행 명령과 호출 경로
- 입력 circuit의 gate set, PCB 변환 설정, 처리하지 못하는 입력의 기준
- operation의 timestep 정의와 input/output 정점 제외 여부
- ready 순서, magic-state admission 순서, terminal 선택 방법
- initial routing, rerouting, final drop 순서와 마지막 tie-breaking
- 공급 모형, terminal 위치·수, preparation cycles, 초기 재고, tick/consume 순서
- 완료·실패·idle 제한·timeout의 현재 처리
- 난수가 실제로 쓰이는 위치. seed 인자가 있다고 실제 효과가 있다고 단정하지 않는다.

참조 코드의 convert_to_PCB 기본 설정은 final Clifford를 생략할 수 있다 [R3, R7]. 실험을 위해 이를 임의 변경하지 말고, 보고서의 비용 대상을 **기존 전처리 규약 아래의 PCB 작업**으로 명시한다. 원본 전체 알고리즘의 모든 물리 비용을 계산했다고 주장하지 않는다.

### 2.3 P0 완료 기준

변경 전 baseline의 작은 입력에 대해 스케줄, 완료 상태, timestep, route 결과를 보존한다. 연구용 입력과 설정을 재생할 수 있어야 한다. 환경 문제는 작은 smoke run으로 해결하며, 아직 전체 benchmark sweep을 시작하지 않는다.

## 3. 두 정책의 정확한 정의 — 작업 P1

### 3.1 공통 정의

한 final-drop 반복에서 성공적으로 routing된 활성 연산을 고려한다.

- $R_g$: 기존 _routing_nodes_used가 반환하는 연산 $g$의 routing-node 집합.
- $u(v)$: 현재 활성 route들이 자원 정점 $v$를 사용하는 횟수.
- $b(v)$: 기존 자원 용량. 참조 구현의 해당 단계는 일정 capacity를 사용한다.
- $O=\{v:u(v)>b(v)\}$: 현재 overfull 자원 집합.
- $c_g=|R_g\cap O|$: 해당 route가 사용하는 overfull routing node의 수.
- $\ell_g=|R_g|$: 기존 코드의 route-size 기준.
- $C=\{g:\text{활성 route가 성공했고 }c_g>0\}$: defer 후보 집합.

$c_g$를 pairwise conflict degree, route 길이, 총 초과 용량 합으로 바꾸지 않는다. $\ell_g$ 역시 기존 helper의 반환 집합으로 계산한다.

### 3.2 Congestion baseline

사전식 순서로 다음 key를 최대화한 연산을 defer한다.

$$
g_{\mathrm{cong}}\in\operatorname*{arg\,max}_{g\in C}(c_g,\ell_g).
$$

완전 동률이면 기존 후보 순서에서 처음 선택되는 연산을 유지한다. 참조 코드의 엄격한 비교 연산에 따른 tie-breaking을 보존한다.

### 3.3 Criticality 우선

$$
g_{\mathrm{crit}}\in\operatorname*{arg\,max}_{g\in C}(-\kappa_g,c_g,\ell_g).
$$

작은 $\kappa_g$를 먼저 defer해 큰 $\kappa_g$를 보호한다. Criticality가 같으면 기존 congestion·route-size·최종 동률 처리와 같아진다.

**구현 함정:** 기존 best_score=(-1,-1) 초기값과 best_score[0] <= 0 종료 조건을 새 key에 그대로 사용하지 않는다. 새 key의 첫 항은 음수다. 후보가 비었는지로 종료하고, best_score=None 또는 실제 첫 후보로 초기화한다.

개념적인 selector는 다음과 같다. 실 코드의 순서는 기존 순서를 보존한다.

~~~python
candidates = [g for g in active_successful_routes_in_original_order
              if conflict_count(g) > 0]
if not candidates:
    stop_dropping()

if policy == "congestion":
    key = lambda g: (conflict_count(g), route_size(g))
elif policy == "criticality":
    key = lambda g: (-kappa[g], conflict_count(g), route_size(g))

chosen = max(candidates, key=key)  # 동률이면 첫 후보 유지
~~~

하나를 drop한 뒤 usage, overfull, 각 후보의 $c_g$를 갱신하고 다음 drop을 결정한다. 해당 timestep 시작 때의 congestion 점수로 모든 drop 순서를 미리 정하지 않는다.

### 3.4 Criticality DAG

$G=(V_{\mathrm{op}},E_{\mathrm{base}})$는 실제 PCB 입력의 operation 정점과 기존 readiness 의존성으로 구성한다.

단위 operation duration에서는

$$
\kappa_g=
\begin{cases}
1,&\operatorname{Succ}(g)=\varnothing,\\
1+\max_{h\in\operatorname{Succ}(g)}\kappa_h,&\text{그 외}.
\end{cases}
$$

- Qiskit input/output 정점을 operation으로 세지 않는다.
- 같은 두 operation을 잇는 여러 wire가 있다고 경로 길이를 중복 계산하지 않는다.
- 전체 후속 DAG를 보고 계산한다. 현재 ready 집합만으로 계산하지 않는다.
- Multi-qubit operation은 기존 실행 모형의 하나의 atomic operation으로 취급한다.
- 기존 DAG와 duration이 고정이면 처음 한 번 역위상순서로 계산한다. 정점 수 $n$, 간선 수 $m$에 대해 시간은 $O(n+m)$이다.
- 위상순서는 계산용이다. 실행용 ready 목록을 criticality 순으로 재정렬하지 않는다.
- Route tile 수나 magic preparation time을 임의로 정점 duration에 넣지 않는다.

로컬 실행 모형이 실제로 비균일 operation duration을 사용한다면, 고정 duration $d_g$를 써서 $\kappa_g=d_g+\max_h\kappa_h$로 일반화하고 이유를 기록한다. 모형 자체를 새로 바꾸지는 않는다.

### 3.5 실제 수정 경계

수정은 (a) operation ID와 $\kappa$ 계산, (b) route index와 operation의 정확한 대응 전달, (c) final-drop selector, (d) 연구용 기록과 실행 wrapper에 한정한다.

Terminal 집합의 내용만으로 operation을 역매핑하지 않는다. 동일한 terminal 구성을 가진 다른 연산이 있을 수 있으므로 안정적인 operation ID와 route index의 대응을 명시한다. ID를 추가한다고 기존 후보 순서가 바뀌지 않도록 한다.

Operation ID는 동일하게 직렬화된 PCB 입력의 각 연산 occurrence를 구별하도록 pair 실행 전에 결정한다. 객체 주소나 가변 route-list 위치를 operation ID로 사용하지 않는다. Route index와 ID의 대응은 후보 필터링, routing 실패, drop 이후에도 정확히 유지·갱신한다.

Negotiated routing, greedy initial order, rerouting, magic-state admission, terminal selection, layout, mapping, 시간 진행 규칙은 두 정책에서 동일하다. Defer 결과 때문에 이후 상태가 달라지는 것은 허용되는 정책 효과다.

## 4. 구현 검증 — 실험 E0 / 작업 P2

아래 검증은 연구 결과의 유효성에 직접 필요한 최소 검증이다.

| 검증 | 기대 결과 |
|---|---|
| 짧은 chain·branch·join DAG의 $\kappa$ | 손으로 계산한 longest suffix와 일치 |
| 서로 다른 $\kappa$의 충돌 후보 | criticality 정책은 작은 $\kappa$를 defer |
| 모든 $\kappa$가 같은 후보 | 원래 congestion 정책과 완전히 동일 |
| 낮은 $\kappa$지만 $c_g=0$인 연산 | defer 후보에서 제외 |
| $\kappa>1$뿐인 충돌 | 음수 key 초기값·종료 조건 때문에 drop이 누락되지 않음 |
| 여러 번 drop해야 하는 상태 | 매 drop 후 현재 overfull을 반영 |
| 동일 terminal 형태의 다른 operation | ID·route 대응이 섞이지 않음 |
| 정책 hook을 추가한 congestion 모드 | 변경 전 baseline과 결정·스케줄·완료 상태 일치 |

Route-level selector fixture는 구현 단위 검증에 사용한다. 이것만으로 실제 회로 성능을 주장하지 않는다.

작은 end-to-end 실행에 대해 전체 operation의 정확한 완료, dependency 준수, 동시 자원 용량, magic-state 가용성과 소비를 검사한다. 이는 기존 추상 실행 모형의 검증이며 surface-code 회로의 물리적 정확성 전체를 새로 증명하는 작업은 아니다.

공통 오류를 고친 경우 원본 결과와 수정 결과를 구분하고, 동일 공통 수정 위에서 두 정책을 다시 비교한다.

## 5. 실험 구성

### E1. 작동 원리를 확인하는 작은 진단 회로

유효한 원본 회로 또는 기존 파이프라인이 받는 PCB 입력으로 만든다. PCB 변환 후에도 의도한 dependency 구조와 routing 충돌이 유지되는지 확인한다.

- 긴 후속 chain과 짧은 chain이 routing 자원을 두고 충돌하는 예제.
- 충돌 후보들의 $\kappa$가 같은 대조 예제.
- 하나의 연산 보호가 여러 다른 연산의 동시 실행을 줄일 수 있는 예제.
- 같은 회로에서 공급 조건이 선택 기회나 결과를 바꾸는 예제.

예상한 개선이나 악화가 실제로 발생한다고 미리 쓰지 않는다. 구현 결과에 따라 설명한다. 특정 방향의 사례를 찾지 못하면 그 사실을 적는다. 진단 예제는 대표 benchmark 집계와 구분한다.

### E2. Pilot: 비용과 정보량 확인

작은 benchmark·layout·공급 조건으로 다음을 조사한다.

1. 실제 Harvest 경로가 실행되는가?
2. Rerouting 후에도 충돌이 남아 final drop에 도달하는가?
3. 현재 충돌 후보의 $\kappa$에 차이가 있는가?
4. 두 규칙이 동일 상태에서 서로 다른 대상을 고르는가?
5. 한 실행의 시간·메모리·로그 크기는 어느 정도인가?
6. 입력 변환 실패, 모든 연산의 직렬화, 동일 seed 반복 등으로 실험이 무의미해지지 않는가?

대표 benchmark에서 선택 차이가 없다는 이유만으로 해당 결과를 버리지 않는다. 차이의 작동 원리는 별도 진단 예제로 확인한다. Pilot 뒤에는 본 실험 manifest를 고정하고, 선정·제외 기준을 기록한다.

### E3. 대표 benchmark의 paired comparison

기존 저장소가 지원하는 회로부터 사용한다. 최소 시작 범위는 다음과 같고, 정확한 입력은 P0·E2에서 확정한다.

| 축 | 시작 범위 |
|---|---|
| 회로 | 서로 다른 기존 benchmark 계열 2종 이상 |
| 규모 | 계열별 처리 가능한 작은·중간 규모 |
| Layout | 기존 구성법 안에서 여유 있는 조건과 제약이 큰 조건 |
| 공급 | 충분한 공급과 제한된 결정적 공급 |
| 정책 | congestion, criticality 두 개 |

예를 들어 2계열·2규모·2layout·2공급이면 16개 입력 조건이며 각 조건에 두 정책을 실행한다. 이는 통계적 검정력을 보장하는 수가 아니라 시작할 수 있는 작은 grid다.

기존 회로 생성·mapping에 의미 있는 난수가 있을 때만 독립 인스턴스를 추가한다. 결정적인 동일 입력을 seed 이름만 바꾸어 반복한 결과를 독립 표본으로 세지 않는다.

- 각 pair는 동일한 직렬화 입력·DAG·layout·mapping·공급 설정·초기 상태를 공유한다.
- 각 정책 실행마다 scheduler, router, factory, history 등 가변 상태를 새로 만든다.
- Factory 위치·수와 초기 재고를 기록한다. 사전 충전 재고를 사용하면 초기 준비시간이 제외된 조건임을 밝힌다.
- 제한된 공급은 동일한 공급 규칙을 적용한다. 소비 시점이 달라져 이후 가용성이 달라지는 것은 정책 효과다.
- 합법적인 layout을 사용하고 개별 연산도 route할 수 없는 구성은 구조적 실패로 분류한다.
- Post-pruning을 스케줄 중 재적용하거나 정책별로 layout을 재최적화하지 않는다.
- Routing·공급 병목은 관측된 충돌·대기 기록으로 진단하며, 설정 이름만으로 단정하지 않는다.

### E4. 개선·악화·무차이 사례 분석

전체 E3 결과를 집계한 후 규칙을 정해 사례를 고른다. 기본은 큰 개선 1건, 큰 악화 1건, 선택은 달랐지만 makespan이 같은 1건이다. 해당 유형이 없으면 없다고 기록한다. 작은 E1 예제도 함께 사용할 수 있다.

- 최초로 정책 선택이 달라지는 공통 상태를 찾는다.
- 후보별 operation ID, $\kappa_g,c_g,\ell_g$, route와 가용 공급을 확인한다.
- 이후 어떤 후속 chain이나 동시 실행이 지연되는지 설명한다.
- 이력이 갈라진 뒤 서로 다른 실행의 “몇 번째 defer”를 같은 상황으로 간주하지 않는다.
- 관측된 실행 이력으로 설명할 수 있는 범위와 원인이 확정되지 않은 부분을 구분한다.
- 사례의 극단값을 평균적인 효과로 일반화하지 않는다.

실제 pipeline에서 차이가 전혀 발생하지 않았다면 그 조건을 보고하고, 정책 선택 기회의 부족과 최종 성능 효과의 부재를 구분한다.

## 6. 측정·로그·통계

### 6.1 주 지표와 보조 지표

$L_{\mathrm{cong}}$, $L_{\mathrm{crit}}$는 모든 operation을 완료할 때까지의 logical scheduling timestep 수다.

$$
\Delta_L=
\frac{L_{\mathrm{cong}}-L_{\mathrm{crit}}}{L_{\mathrm{cong}}}.
$$

$\Delta_L>0$은 criticality의 개선, 음수는 악화, 0은 동일이다. 절대 timestep 차이도 함께 기록한다. 빈 회로와 분모가 0인 입력은 성능 비율 집계에서 별도 분류한다.

고정 layout 면적 $A$에 대해 $V=A L$을 보고할 수 있으나 개선율은 makespan과 같다. 사용된 routing-node 수, pruning 후 남은 그래프 크기, logical tile 면적, physical qubit 수를 혼용하지 않는다.

보조 지표:

- compiler wall-clock, peak memory, $\kappa$ 계산시간
- operation 수, dependency depth, ready/admitted 크기
- final-drop 호출 수, 총 defer 수, 같은 operation의 반복 defer 수
- 동일 상태의 두 선택이 달라지는 횟수와 그 기회 수
- reroute 수, 현재 overfull 정도, 공급 admission에 막힌 operation 수
- 완료·실패·timeout 상태

Defer 횟수는 operation별 대기시간과 같지 않다. Factory가 idle이라고 보고하는 cycle이 각 operation의 공급 대기시간 전체와 같은지도 확인한다. 서로 겹치는 routing·공급 대기를 임의로 더해 정확한 시간 분해라고 보고하지 않는다.

### 6.2 최소 데이터 구조

| 파일 | 필수 내용 |
|---|---|
| manifest.json | 입력·DAG·layout·mapping 식별자/해시, 공급 설정, 정책, seed 역할, commit·버전 |
| runs.csv 또는 동등 테이블 | pair_id, run_id, policy, status, 전체/완료 operation 수, makespan, runtime, memory, 설정 ID |
| decisions.jsonl | 선택된 진단 run의 timestep·drop 반복·공통 상태 ID, 후보 ID와 점수, 두 규칙의 선택, 실제 선택 |
| summary.csv | 유효 pair별 절대 차이·비율, 병목 조건과 계열 |
| run log | 실행 명령, 예외·timeout·중단 사유와 재개 정보 |

동일 상태에서 두 key를 계산하는 shadow 비교는 상태·route·난수 스트림을 변경하면 안 된다. 후보별 미래 스케줄을 실행하지 않는다.

Compiler runtime은 instrumentation 수준을 함께 표시한다. 두 정책의 선택을 모두 계산하는 진단 로그는 baseline에도 추가 비용을 만든다. **정책 자체의 시간 오버헤드를 주장하려면 별도의 간단한 timing 실행에서 shadow 계산·상세 로그를 끄고, criticality 실행에는 실제 $\kappa$ 계산비용을 포함한다.** 기본 makespan 비교와 진단에는 상세 기록을 사용할 수 있다.

이 timing 실행의 congestion 모드에서는 공통 초기화에 남아 있는 불필요한 $\kappa$ 계산도 끈다. 두 정책의 측정 구간은 같은 입력 준비·스케줄링 범위를 포함하도록 정의하고, 정책에 실제로 필요한 계산비용을 각각 포함한다.

### 6.3 집계 규칙

- 양쪽 모두 유효하게 완료한 pair로 makespan 차이를 계산한다.
- 실패·timeout·미완료 pair 수와 어느 정책에서 발생했는지 전체 분모와 함께 보고한다.
- 유효 pair만의 속도 결과에 survivorship bias가 있을 수 있음을 실패 분포와 함께 해석한다.
- 계열·규모·layout·공급 조건별로 개선/동률/악화 수, 중앙값, 범위를 제시한다.
- 전체 집계의 가중 단위를 명시한다. 많은 seed를 준 회로 하나가 전체 결론을 지배하지 않게 한다.
- 동일 run의 수많은 defer 이벤트를 독립적인 성능 표본으로 세지 않는다.
- 충분한 독립 인스턴스가 있을 때만 그 단위에 맞는 불확실성 구간을 계산한다. 작은 결정적 표본에 형식적인 유의확률을 붙이지 않는다.
- 사후 사례 분석과 사전에 고정한 대표 benchmark 집계를 명확히 구분한다.

## 7. 실행 예산과 중단·재개

### 7.1 계산 예산

기본 야간 배치 목표는 약 8시간 이내로 둔다. 사용자 설정이나 pilot 실측에 따라 조정할 수 있으나, batch manifest에 실제 한도를 기록한다. 처음에는 worker 1개로 메모리와 실행시간을 측정한 뒤 병렬도를 정한다.

Pilot에서 관측한 case별 시간으로 총 비용을 추산하고, 회로 규모·인스턴스 수를 조정한다. 사례별 timeout은 두 정책에 같게 적용하며, 실패한 실행을 짧은 makespan으로 저장하지 않는다. 중단·재시도 이력을 남긴다.

**밤샘은 실험 스크립트가 수행한다.** 각 seed마다 LLM을 다시 호출하거나 모델이 로그를 계속 읽으며 대기하는 구조를 만들지 않는다.

### 7.2 재현과 재개

- 입력과 manifest를 먼저 저장하고 실행한다.
- 각 run 완료 시 결과를 기록해 중단 뒤 완료 run을 건너뛸 수 있게 한다.
- 설정·코드·입력 해시가 다른 결과를 같은 run으로 재사용하지 않는다.
- 중간 결과를 덮어쓰기보다 실행 식별자로 보존한다.
- Batch 종료 후 표와 요약 로그를 스크립트로 생성한다.
- OS 절전 등 장시간 실행 조건은 로컬에서 확인한다. 실제 실행 명령을 RUNBOOK에 남긴다.
- 공개 API 비용이 드는 서비스나 원격 GPU는 본 실험에 필요하지 않다.

### 7.3 중단·축소 기준

- Baseline 불일치 또는 스케줄 유효성 실패: 본 실험을 중지하고 원인을 수정한다.
- 입력 변환 문제: 지원 가능한 기존 입력으로 범위를 축소하고 제외 사유를 기록한다.
- 대표 회로에서 final drop이 거의 없음: 무차이 결과를 보존하고 E1에서 정책 작동 여부를 확인한다.
- 시간·메모리 초과: 미리 정한 축소 규칙으로 큰 규모부터 줄이고 양쪽 정책에 똑같이 적용한다.
- 기본 grid와 사례 분석이 완료되면, 결과를 좋게 만들기 위한 추가 탐색을 계속하지 않는다.

## 8. 작업 순서와 완료 기준

| 작업 | 내용 | 완료되어야 다음으로 갈 수 있는 것 |
|---|---|---|
| P0 | 환경·실행 경로·baseline audit | 작은 baseline 재현, 설정과 버전 기록 |
| P1 | $\kappa$, ID 전달, defer selector 구현 | 정책 변경 범위가 국소적임을 코드에서 확인 |
| P2 / E0 | 핵심 검증과 baseline 일치 | 동률·부호·후보·다중 drop·유효성 검사 통과 |
| P3 / E1 | 작은 진단 회로 | 유효 예제와 대조, 의도한 구조 및 정책 차이의 발생 여부 확인 |
| P4 / E2 | Pilot와 manifest 고정 | 비용·선택 기회·실패 조건 파악 |
| P5 / E3 | 야간 대표 benchmark | 유효 결과와 실패 기록, 재개 가능한 raw data |
| P6 / E4 | 사례 분석 | 개선·악화·무차이 또는 관측되지 않은 유형 설명 |
| P7 | 결과 보고서·도표·재현 안내 | 각 주장에 결과 파일·그림·설정 대응 |

마감 전 충분한 보고 시간 확보를 위해 본 실험을 먼저 완료하고 마지막 날까지 구현 범위를 늘리지 않는다. 권장 목표는 12/25까지 주 결과 고정, 12/26–27 문서·그림 검토다. 실제 진척에 맞춰 작업 규모를 줄일 수 있다.

최소 성공 산출물은 **재현 가능한 두 정책, 유효한 비교 표, 정책 차이의 설명, 한계**다. Criticality의 양의 개선율은 완료 조건이 아니다.

## 9. 작업별 Codex 모델 운용

### 9.1 권고의 성격과 기본값

아래 배분은 이 프로젝트의 오류 위험과 반복성을 고려한 작업상 권고다. 이 저장소에서 모델별 성공률을 측정한 실험 결과는 아니다.

공식 안내는 Sol을 일반적인 coding·문서 작업, Astra를 더 복잡한 분석·프로젝트, Luna를 좁고 반복적인 작업에 적합한 출발점으로 제시한다 [M1, M2]. Reasoning 강도를 높이면 사용량이 증가할 수 있으며, Ultra는 subagent를 사용하는 실행 모드다 [M1]. 계정·클라이언트에 표시되는 모델과 effort 옵션을 확인한다.

**기본:** GPT-6.2 Sol / Medium / Standard speed.  
**핵심 구현:** GPT-6.2 Sol / High.  
**별도 심층 검토:** GPT-6.2 Astra / High.  
**Ultra:** 기본 배정 없음. 좁힌 고난도 문제가 남고 병렬 검토의 이득이 있을 때만 고려한다.

### 9.2 작업·실험별 배정표

| 작업/실험 | 기본 모델·강도 | 상향이 필요한 조건 | 모델에 줄 입력 |
|---|---|---|---|
| P0 환경 설치, 파일 위치·실행 경로 확인 | Sol Medium | 코드·의존성 간 모순이 재현되며 원인을 못 좁힌 경우 Sol High | 계획서 0–2절, 관련 파일과 실제 오류 |
| P1 핵심 정책 구현 | Sol High | DAG·route ID·scheduler 상태 경계가 모호하면 Astra High로 해당 부분 검토 | 3절, 변경 함수, 작은 예제 |
| P2 / E0 테스트와 baseline 비교 | Sol Medium | 기준 결과가 어긋나는 원인이 불명확하면 Sol High | 4절, diff, 첫 불일치 trace |
| 핵심 구현 독립 검토 | Astra High, 범위를 제한한 1회 검토 | 검토 후 구체적 미해결 문제가 남을 때만 재검토 | 정책 정의, diff, 검증 결과 |
| P3 / E1 진단 회로 구성 | Sol High | 원하는 DAG·routing 구조가 실제 회로에서 유지되지 않는 문제 | 작은 입력과 변환 후 DAG·route |
| P4 / E2 pilot와 grid 확정 | Sol Medium | 결과 해석의 모형 가정이 충돌하면 Astra High | 요약 표, 실패 유형, 후보 manifest |
| P5 / E3 반복 실행 | LLM 호출 없음: 로컬 Python/shell runner | 실행 오류가 발생했을 때만 Sol Medium으로 제한된 log 분석 | 실패 run의 오류·설정 |
| 결과 CSV 검증·집계·도표 코드 | Sol Medium | 지표 정의와 raw data가 맞지 않을 때 Sol High | schema, 요약, 관련 분석 코드 |
| P6 / E4 실패·역전 원인 분석 | Astra High | 최소 반례로 좁혔는데 설명 불가능할 때만 Extra high 검토 | 선정 사례의 작은 trace와 DAG |
| P7 Markdown/LaTeX 초안 | Sol Medium | 주장과 증거 관계의 판단은 Astra High 검토로 분리 | 고정된 결과 표·그림·한계 |
| 최종 연구적 검토 | Astra High, 범위를 제한한 1회 검토 | 새 실험 필요성이 구체적으로 확인된 경우만 조치 | 결과 요약, 주장-증거 대응, 사례 |
| 표 정렬·경로·문구·LaTeX 형식 수정 | Luna Low 또는 기존 Sol Medium | 수식·지표 의미가 바뀌는 수정은 Sol 이상 | 해당 부분과 원하는 형식 |

Luna나 Terra를 반드시 추가할 필요는 없다. 모델을 자주 바꾸며 설명을 반복하는 비용을 줄이려면 **Sol과 Astra 두 개만 사용해도 충분한 구성**이다. Terra는 이후 그림·PPT의 시각 검토가 주된 작업일 때 선택적으로 고려한다.

### 9.3 토큰 절약 규칙

1. 구현은 Sol에서 이어가고 Astra에는 전체 대화 대신 특정 diff·증거·질문을 묶어서 전달한다.
2. 모든 seed 실행과 CSV 집계는 스크립트로 수행한다. 매 run마다 “결과 봐줘”를 요청하지 않는다.
3. 기본적으로 한 작업 에이전트를 사용한다. 동일 내용을 여러 에이전트가 반복 읽는 검토를 상시 돌리지 않는다.
4. 오류 분석은 “실패 입력, 실행 명령, 오류 요약, 관련 함수, 시도한 조치”를 먼저 정리한다.
5. 같은 문제에 근거 없는 수정을 반복하지 않는다. 예를 들어 두 번의 수정에도 동일 실패라면 재현 사례를 줄인 뒤 모델/강도를 올린다. 횟수는 작업 운영 기준이며 성능 보장은 아니다.
6. STAGE_STATUS.md를 짧게 유지한다: 완료 항목, 현재 commit, 다음 명령, 실패, 확정된 결정, 결과 경로.
7. 출력은 요약·차이·실패만 읽는다. 전체 로그와 repository 파일 목록을 매번 모델 context에 넣지 않는다.
8. 모델을 바꿀 때마다 전체 설계를 다시 쓰게 하지 않는다. 본 계획의 결정은 유지한다.
9. 긴 실행의 진행률은 파일에 기록한다. 모델의 반복 polling을 성능 실험의 필수 절차로 만들지 않는다.
10. 가능한 경우 사용량/credit 기록을 단계별로 남겨 실제 절약 여부를 확인한다. 특정 절약률을 미리 약속하지 않는다.

CLI에서는 공식 문서에 따라 모델을 선택할 수 있다 [M1].

~~~bash
codex --model gpt-6.2-sol
~~~

Reasoning 강도는 지원되는 /model 메뉴나 앱의 모델/고급 선택에서 바꾼다. 로컬 계정에 없는 모델 ID를 임의로 강제하지 않는다. 이 계획서는 사용자의 전역 모델·권한 설정을 자동 변경하는 지시가 아니다.

## 10. 파일 구성과 결과 문서

기존 repository 구조를 우선한다. 다음은 필요한 역할이며, 이미 같은 역할의 파일이 있으면 확장한다.

| 산출물 | 역할 |
|---|---|
| B_CODEX_PLAN.md | 이 실행 명세 |
| STAGE_STATUS.md | 단계 간 짧은 인수인계 |
| docs/baseline_audit.md | 코드·모형·baseline 확인 |
| 실험 config와 manifest | 고정 grid, 실제 입력·설정 |
| study runner | 두 정책 실행, timeout, checkpoint, resume |
| analysis script | raw 결과에서 표·그림 재생성 |
| results/… | raw run, summary, 선택된 trace |
| reports/B_results.md | 최종 연구 보고서 |
| reports/figures/… | PNG 및 가능하면 PDF/SVG 도표 |
| RUNBOOK.md | 검증·pilot·batch·분석의 실제 명령 |

문서 작성 시점에는 위 runner나 결과 파일이 존재한다고 가정하지 않는다. Codex가 구현 후 실제로 검증한 명령을 RUNBOOK에 기록한다.

최종 보고서 필수 구성:

1. 연구 질문과 두 정책의 정확한 정의
2. 기존 연구와의 관계 및 이번 비교 범위
3. DAG·시간·layout·공급 모형
4. 입력 선정과 고정된 실험 조건
5. 전체 결과와 실패·timeout 분포
6. 최초 선택 분기와 개선·악화·무차이 사례
7. Compiler 비용과 instrumentation 조건
8. 위협 요인: DAG 표현, PCB 비용 범위, 공급 모형, 표본, scope
9. 재현 방법과 raw data 경로

필수 그림은 정책별 makespan 비교, 조건별 개선/악화 분포, 작은 사례의 시간표·routing 그림 정도로 제한한다. 수치는 raw data에서 생성한다. 모델이 성능 수치나 실패 사례를 만들어 채우지 않는다.

## 11. 최종 완료 체크

- [ ] 실제 Harvest 경로와 baseline commit·모형 확인
- [ ] 원본 baseline과 hook 추가 후 congestion 모드 일치
- [ ] 동일 operation DAG, 기존 readiness·공급·routing 순서 유지
- [ ] 두 정책의 후보·key·동률·갱신·종료 조건 검증
- [ ] 모든 완료 스케줄의 dependency·자원·공급 유효성 확인
- [ ] Pilot 후 대표 manifest 고정
- [ ] 같은 입력·초기 상태의 paired 결과와 실패 분포 보존
- [ ] 정책 선택 기회와 실제 불일치 여부 확인, 미발생 시 조건과 이유 기록
- [ ] 개선·악화·무차이 또는 미관측 이유 설명
- [ ] 주장의 범위가 고정 layout과 기존 PCB 실행 모형에 맞음
- [ ] 스크립트로 표·그림·보고서 수치를 재생성 가능
- [ ] 실행 스크립트와 모델 작업을 분리하고 사용량을 불필요하게 늘리지 않음

## 12. 출처

문헌·코드의 명시적 사실은 아래 자료에 근거한다. 실험 구성, 모델 배분, 예산과 완료 기준은 본 연구를 위한 설계 결정이다.

- [R1] Pflieger et al., Harvest: Resource-Aware Quantum Compilation for Magic State Protocols, arXiv:2608.03315. https://arxiv.org/abs/2608.03315
- [R2] Wang et al., Demand-Driven Routing Space for Lattice-Surgery Compilation, arXiv:2610.30747v1, §5.2 및 Appendix E. https://arxiv.org/html/2610.30747v1
- [R3] Harvest PCB conversion. https://github.com/jannikpflieger/harvest_magic_state/blob/05b260e08f0199a8159219f9678ebd8fb0d55a39/src/harvest/compilation/pauli_block_conversion.py
- [R4] Harvest scheduler. https://github.com/jannikpflieger/harvest_magic_state/blob/05b260e08f0199a8159219f9678ebd8fb0d55a39/src/harvest/routing/scheduler.py
- [R5] Harvest layout engine / final greedy-drop. https://github.com/jannikpflieger/harvest_magic_state/blob/05b260e08f0199a8159219f9678ebd8fb0d55a39/src/harvest/layout/engine.py
- [R6] Harvest deterministic factory. https://github.com/jannikpflieger/harvest_magic_state/blob/05b260e08f0199a8159219f9678ebd8fb0d55a39/src/harvest/routing/magic_state_factory.py
- [R7] Qiskit LitinskiTransformation, v2.3. https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.3/qiskit.transpiler.passes.LitinskiTransformation
- [R8] Qiskit DAGCircuit. https://quantum.cloud.ibm.com/docs/en/api/qiskit/qiskit.dagcircuit.DAGCircuit
- [M1] OpenAI, Models for ChatGPT Work and Codex. https://learn.chatgpt.com/docs/models
- [M2] OpenAI, Model selection. https://developers.openai.com/api/docs/guides/model-selection

모델 안내 확인일: 2026-12-11. 실제 로컬 계정·클라이언트의 모델 가용성과 표시 이름이 우선한다.

