# 실험 A. 항등회전을 제거하면 두 defer 정책의 비교가 달라지는가?

2026-12-12 · QUICK 학기 프로젝트 · 실행 전 계획서 1/3  
**순서**　A 전처리 검증 → [B 공급 조건](B_magic_supply.md) → [C 배치 방향](C_layout_orientation.md)

## 1. 연구 질문

현재 Harvest 경로는 `PauliEvolution`의 회전 각도와 관계없이 한 연산에 한 timestep과 magic state 한 개를 배정한다. 회전 각도가 정확히 0이면 해당 연산은 항등연산이다. 이런 연산도 자원을 예약하고 후속 사슬 길이에 포함되므로 두 정책이 서로 다른 결정을 내릴 수 있다.

**기존 264개 회로의 PCB에서 정확히 0인 회전만 제거했을 때, congestion과 criticality의 상대적인 우열이 얼마나 달라지는지 측정한다.** 전처리로 두 정책 모두 빨라진 정도와 두 정책 사이의 차이가 변한 정도를 따로 계산한다.

[기존 확장 보고서](../reports/B_expanded.md) · [PCB 생성 경로](../study/experiment.py) · [magic-state 필요 판정](../harvest/src/harvest/compilation/utils.py)

## 2. 비교할 입력과 조건

기준 자료는 [확장 manifest](../results/expanded/main/manifest.json)의 QPY 264개와 [기존 비교표](../results/expanded/main/summary.csv)다. 기준 manifest ID는 `1f8a9d08a216a76aedbea66a00d8ce94acf31c69b6d94e82f25b66730429f058`이다.

| 항목 | 기준 A0 | 항등회전 제거 A1 |
| --- | --- | --- |
| 원본 입력 | 기존 QPY와 seed | A0와 같은 QPY와 seed |
| 전처리 | 기존 `convert_to_PCB(fix_clifford=False)` | 같은 변환 직후 정확히 0인 회전만 제거 |
| DAG | 보존된 원본 PCB의 wire order | 남은 연산의 wire order로 다시 생성 |
| 정책 | congestion, criticality | congestion, criticality |
| Layout | compact, spaced | 같은 preset, 배열, mapping과 위쪽 포트 3개 |
| 공급 | unlimited, 유한 factory의 cooldown 5 | A0와 동일 |
| 비교 쌍 | 보존된 1,056쌍 | 264 × 2 × 2 = **1,056쌍** |

A1은 두 정책을 각각 새로 실행해 **2,112회**를 계획한다. 제거 대상이 없는 입력도 포함해 기존 경로와의 일치를 검증한다. A0는 원자료의 해시와 완료 상태를 대조한 후 참조한다. Pilot과 검증용 재실행은 본 집계에서 제외한다.

**앞선 탐색에서 확인한 점검 사례**는 12큐비트 VQE-SU2의 compact·unlimited 조건이다. 192개 중 48개가 0 회전이었고, 기존 158 대 153 step이 제거 후 116 대 116 step으로 관측됐다. 이 값은 재현할 관찰값이다. 전체 입력에서 같은 방향의 변화가 나타날지는 이번 실험에서 확인한다.

## 3. 항등회전 제거 규칙

1. 원본 QPY의 SHA-256을 확인하고 기존 변환으로 A0 PCB를 만든다. 원본 PCB 순번을 `source_op_id`로 기록한다.
2. 단일 Pauli 항이고 실수 계수가 유한한 `PauliEvolution`에서 수치로 확정된 시간 파라미터가 정확히 `0.0` 또는 `-0.0`인 경우에만 제거한다. 작은 비영 각도와 0이 아닌 Clifford 각도는 유지한다. 미결정 파라미터나 예상 밖의 연산 형식은 입력 검증 오류로 기록한다.
3. 남은 연산의 순서·Pauli 항·계수·각도·qubit 대응을 보존한다. 연산 결합, 교환, 재합성은 범위 밖이다. 삭제 목록과 `source_op_id → A1 op_id` 대응을 남긴다.
4. A1 PCB에서 DAG를 다시 만든다. 삭제된 정점의 앞뒤에 남은 연산이 같은 wire에서 연속하게 되면 그 순서를 의존성에 반영한다. 새 DAG에서 bottom-level을 한 번 계산한다.
5. 변환 후 두 정책이 같은 A1 DAG와 operation ID를 사용하는지 확인한다. A0와 A1은 연산 수가 달라질 수 있으므로 전처리 간 추적에는 `source_op_id`를 사용한다.

단위 소비 가정은 남은 모든 회전에 계속 적용한다. 이번 실험에서 측정하는 양은 해당 PCB 작업의 logical makespan이다. 임의 회전의 Clifford+T 합성 비용과 실제 물리 T 소비량은 별도 질문이다.

## 4. 세 실험에 공통으로 적용할 실행 규칙

### 두 정책과 지표

성공한 활성 route 가운데 현재 overfull인 routing cell을 하나 이상 지나는 연산만 후보로 둔다. $c_g$는 해당 cell 수, $\ell_g$는 route의 routing cell 수, $\kappa_g$는 해당 연산을 포함한 최장 후속 연산 사슬 길이다.

| 정책 | 사전식으로 최대화하는 defer key |
| --- | --- |
| Congestion | $(c_g,\ell_g)$ |
| Criticality | $(-\kappa_g,c_g,\ell_g)$ |

완전 동률에서는 기존 후보 순서의 첫 연산을 선택한다. 매 drop 후 usage와 overfull을 갱신한다. 두 정책에서 ready 순서, admission, terminal 선택, initial routing과 rerouting의 규칙을 통일한다. 실제 packer는 `max_iters=4`, `alpha=2.0`, `beta=1.5`, `capacity=1`, `stagnation_limit=2`, `greedy_order=min_size`를 사용한다. [기준 명세 3–7절](../B_CODEX_PLAN.md) · [정책 구현](../harvest-defer.patch)

한 비교 쌍은 한 입력·전처리·배치·공급 조합에서 실행한 두 정책이다. 전체 연산이 완료될 때까지의 timestep 수를 $L$이라 둔다.

$$
D=L_{\mathrm{cong}}-L_{\mathrm{crit}},\qquad
R=100D/L_{\mathrm{cong}}.
$$

$D>0$은 criticality 개선, $D=0$은 동일, $D<0$은 악화다. 두 정책 모두 유효하게 완료한 비어 있지 않은 쌍만 성능 통계에 포함한다. 실패, timeout, 미완료, 빈 회로, 누락은 전체 예정 수를 분모로 별도 집계한다.

모든 단계에서 처음으로 **drop 대상이 다른 시각**, 처음으로 **실제 실행한 연산 집합이 다른 시각**, **최종 makespan 차이**를 기록한다. 같은 step에서 drop 순서만 달라지는 사례도 센다. 최초 drop 전까지 공통 상태 ID와 후보를 대조하고, 이후에는 각 경로의 완료 연산과 후속 사슬을 추적한다. 서로 다른 경로의 같은 순번 drop을 동일 상태로 간주하지 않는다.

### 보존·재현·실행 예산

- 실행 전 [기존 1,056쌍 원자료](../results/expanded/main/), [기존 16쌍](../results/main/), 재실행 기록, 보고서와 ZIP의 해시를 별도 위치에 기록하고 종료 후 대조한다. 기존 확장 runner의 재현에 필요한 소스와 환경 지문도 보존한다.
- 새 출력은 `results/followup/A/`, `B/`, `C/` 아래에 둔다. [기존 runner](../study/expanded_batch.py)와 [검증기](../study/verify_replay.py)를 재사용한다. Pilot 후 본 실행 전에 각 단계의 manifest를 고정한다. 원본 QPY, 전처리 규칙과 코드, DAG, 실제 좌표·포트, 공급 모드와 cooldown, 정책, 실행 환경을 식별자에 포함한다.
- 앞 단계와 완전히 같은 조건은 출처 manifest·run ID·raw 해시를 확인해 **기준 관측으로 연결**한다. 다른 코드·입력·설정은 별도 실행으로 기록한다. 조건이 맞지 않으면 두 정책을 함께 재실행한다. 표본을 중복 계수하지 않는다.
- 각 실행마다 scheduler·router·factory를 새로 만든다. 세 단계 합계 약 8시간을 기본 계산 예산으로 잡고, 단계별 pilot에서 worker 1개로 비용을 측정한다. 기존의 worker 6개·run당 480초는 산정 출발점이다. 실제 한도와 단계별 남은 예산을 manifest에 명시하고 양쪽 정책에 동일하게 적용한다.
- Run별 원자적 checkpoint, progress, timeout·중단·재시도 이력을 남긴다. 예산 소진 시 빠진 조건을 표시하고 재개한다. Baseline 또는 스케줄 검증 실패 시 원인 확인이 우선이다. 진단 계측 시간은 정책별 순수 compiler 비용으로 해석하지 않는다.
- 완료 스케줄에서 operation 발생별 1회 완료, 선행 관계, route 연결·cell 용량, 포트 자격과 소비·cooldown을 검사한다. 결과는 회로별, 계열·규모별, layout·공급별로 집계한다. 전체 쌍 평균과 계열·규모 균등 평균을 함께 제시하고, 동일 입력의 반복 조건을 독립 회로로 더하지 않는다.

## 5. 실행 순서와 완료 기준

| 순서 | 확인할 내용 | 통과 기준 |
| --- | --- | --- |
| A-1 | 264개 입력의 제거 대상 전수 조사 | 입력별 원본 수 = 제거 수 + 잔존 수. 앞선 점검의 VQE-SU2 576개, QNN 288개를 대조하고 차이가 나면 원인 기록 |
| A-2 | 작은 검증 회로 | ±0, 매우 작은 비영 각도, 반복 연산, 중간 삭제, 전체 삭제를 검사한다. 작은 회로는 전후 연산자의 동등성도 확인한다. |
| A-3 | Pilot | VQE-SU2·QNN 12q, QFT 12q와 QAOA 12q 첫 seed를 두 layout·두 공급에서 확인한다. 제거가 없는 입력의 DAG·선택·스케줄이 기존과 일치해야 한다. |
| A-4 | 본 실행과 분석 | 1,056개 조건의 상태와 A0 대응을 확인한다. 변경 입력과 무변경 입력의 결과를 별도 표로 제시한다. |
| A-5 | B·C용 입력 확정 | A1의 순서화된 PCB 연산 목록, ID 대응표, DAG 해시를 고정하고 이후 실험에서 동일성을 검사한다. |

**보고서에 답할 질문**은 항등회전이 사라지면서 두 정책의 우열이 바뀌었는가이다. 각 조건에서 정책별 전처리 차이 $L_{A0,p}-L_{A1,p}$와 정책 간 격차 변화 $D_{A1}-D_{A0}$를 함께 구한다. 연산 수가 줄어 두 정책 모두 단축된 효과를 criticality의 효과로 세지 않는다. 개선·동일·악화의 3×3 전이표와 VQE-SU2·QNN의 대표 시간표를 제시한다.

예정 산출물은 `results/followup/A/`의 `manifest.json`, `operation_map.jsonl`, `preprocessing.csv`, `runs.csv`, `summary.csv`, `transition.csv`, `failures.csv`와 선택 사례 trace다. 최종 보고서 편집 방식은 [C 계획서 마지막 절](C_layout_orientation.md)에 정리했다.
