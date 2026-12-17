# 실험을 연결한 판단

[최초 연구 질문](../conference/B/B_CODEX_PLAN.md)은 **재배선 후 충돌이 남을 때 어떤 연산을 미루면 전체 회로가 먼저 끝나는가**였다. 같은 초기 DAG와 배치에서 정책을 바꾸고, 선택이 갈린 뒤의 실제 이력을 각각 끝까지 관측했다.

| 시기 | 이전 관찰에서 생긴 질문 | 실험과 다음 판단 |
| --- | --- | --- |
| 12월 11일 | 긴 사슬을 보호하면 항상 빨라지는가? | [초기 16쌍](../conference/B/reports/B_results.md)과 [확장 1,056쌍](../conference/B/reports/B_expanded.md)에서 개선·동률·악화가 모두 나왔다. 특히 공급에 따라 시간 차이가 크게 달랐다. |
| 12월 12일 | 쓸모없는 작업, 공급, 배치가 승패를 바꾸는가? | [A·B·C 통합 결과](../conference/B/reports/B_expanded_v3.md)에서 항등회전 제거 후 순위는 거의 유지됐다. 공급 간격과 배치의 영향은 컸다. QAOA와 Harvest random의 차이를 더 좁혀 보기로 했다. |
| 12월 15일 | 정책 이름과 실제로 작용한 정보가 같은가? | [D](../conference/B/reports/B_experiment_D.md)는 10개 정책으로 사슬 길이, 혼잡 셀 수, 경로 크기의 사용 여부와 순서를 바꿨다. F1에서 KCL과 CKL의 첫 분기가 P3에 집중됐다. |
| 12월 15일 | 첫 충돌만 보면 어느 결정이 나은지 알 수 있는가? | [E](../conference/B/reports/B_experiment_E.md)는 사슬 길이와 첫 충돌을 맞춰도 이후 두 잎의 경합에 따라 승자가 바뀌는 예를 보였다. |
| 12월 15일 | P3에서 놓치는 동시 실행 기회를 복구하면 얼마나 빨라지는가? | [F](../conference/B/reports/B_experiment_F.md)는 잎 하나만 남는 상황을 고쳤다. [G0·G1](../conference/B/reports/B_experiment_G.md)은 교정 뒤에도 **중심만 남는** 첫 기회를 따로 비교했다. |
| 12월 16일 | 첫 기회에서 관측한 경향이 이후에도 유지되는가? | [G2](../conference/B/reports/B_experiment_G2.md)에서는 최초 기회를 그대로 지나고 각각의 후속 한 곳에서 행동을 바꿨다. 사슬 격차 3에서 승자가 바뀌는 경향은 재현되지 않았다. |
| 12월 17일 | 다음 한 step을 미리 보면 손해를 피할 수 있는가? | [G2b](../conference/B/reports/B_experiment_G2b.md)는 다음 step의 실행량·DAG 활성화·경합을 가상 배선으로 기록했다. 같은 빈도의 무작위 행동보다 좋은 시점을 골랐지만 고정 BC를 앞서지 못했다. |
| 12월 17일 | 확실히 유리해 보일 때만 중심을 보호하면 어떤가? | [G2c](../conference/B/reports/B_experiment_G2c.md)는 D에서 전환 기준을 0.25 step으로 정했다. 기존 모형보다 개선됐으나 고정 BC와의 우열은 불확실했다. 손실의 발생 횟수와 크기를 구분하는 [G2d 초안](../conference/B/plans/G2d_large_loss_characteristics.md)이 나왔다. |

## 표본의 역할은 실험마다 달라졌다

- 초기·확장 및 A–C의 전체 비교에서 관측한 경향을 바탕으로 D의 대상인 32·40큐비트 두 계열을 선정했다. D는 그 범위에서 기준별 효과를 살폈다.
- F에서는 새 seed의 80회로를 준비해 두 계열에서 반복 교정을 검증했다. 같은 회로도 compact와 spaced에 각각 배치했다.
- G2 이후에는 QAOA·F1에 집중했다. 벤치마크 F1의 중심 선택 기회 4,056건 중 3,895건이 QAOA에 있었다. 이 수치는 [G0의 검출 결과](../conference/B/reports/B_experiment_G.md)다.
- G2b·G2c의 F NEW는 F 때 새로 도입한 회로 중 QAOA 40회로다. G2에서 이미 완주 결과를 보았다. 이후 평가의 역할은 **기존 표본 재검토**다. 새 회로에서의 일반화는 [별도 검증 과제](experiment_roadmap.md)로 남는다.
