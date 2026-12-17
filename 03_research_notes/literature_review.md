# 선행 연구와 이번 실험의 관계

## Harvest에서 바꾼 결정

Pflieger 외의 [Harvest: Resource-Aware Quantum Compilation for Magic State Protocols](https://arxiv.org/abs/2608.03315)는 배치, 혼잡을 고려한 배선, magic state의 공급과 소비를 함께 다룬다. 두 연산이 DAG상 동시에 준비돼도 같은 공간이나 포트를 요구하면 실제 실행은 달라질 수 있다.

이번 연구에서는 [기준 구현의 배선 엔진](https://github.com/jannikpflieger/harvest_magic_state/blob/05b260e08f0199a8159219f9678ebd8fb0d55a39/src/harvest/layout/engine.py)에서 재배선이 끝난 뒤에도 용량을 넘은 셀이 남는 시점에 주목했다. 이때 활성 경로 하나를 미루고 남은 경로들의 혼잡을 다시 계산한다. **누구를 먼저 미루는가**가 실험 변수다. 기준 버전과 실행 경로는 [초기 검증 기록](../conference/B/docs/baseline_audit.md)에서 확인할 수 있다.

## 긴 의존 사슬을 고려한 이유

Wang 외의 [Demand-Driven Routing Space for Lattice-Surgery Compilation](https://arxiv.org/abs/2610.30747)은 지금 동시에 실행하는 연산 수와 이후 의존성 지연 사이의 관계를 다룬다. 특히 [§5.2의 식 (6)과 (7)](https://arxiv.org/html/2610.30747v1#S5.SS2)을 구분해서 읽어야 한다.

| 항목 | Wang 외 | 이 프로젝트의 초기 비교 |
| --- | --- | --- |
| 의존 사슬 | TDG에서 현재 gate를 포함한 최장 잔여 길이 | PCB 변환 후 Harvest가 준비 상태를 판단하는 operation DAG의 최장 잔여 길이 |
| 결정 단위 | 서로 호환되는 후보 경로 집합 선택 | 남은 충돌에서 미룰 연산 하나 선택 후 재계산 |
| 공간 정보 | 추가로 남겨야 할 행·열의 비용과 예산 | 현재 용량 초과 셀 수와 경로 크기를 우선순위에 반영 |
| 성과 판단 | 회로 수요에 따른 공간 배분과 시공간 부피 | 고정된 초기 배치에서의 논리적 완료 시간 |

단위 시간 DAG의 사슬 길이 $\kappa_g$는 후속 연산이 없으면 1이고, 있으면 $1+\max_{h\in\mathrm{succ}(g)}\kappa_h$다. 이 값은 의존 사슬의 길이를 나타내며 미래의 포트 대기와 경로 경합까지 예측하지는 않는다.

## 보고서에 쓸 주장 범위

> 기존 최장 잔여 의존 사슬 개념을 Harvest의 최종 충돌 해소 단계에 적용하고, 같은 초기 조건에서 어떤 경우에 전체 완료 시간이 달라지는지 비교했다.

[원래 계획의 문헌 범위](../conference/B/B_CODEX_PLAN.md)에 따라 Wang 외의 전체 컴파일러 재현, Harvest의 직접적인 후속 논문이라는 계보, Criticality 도입의 최초성, 전역 최적성은 주장하지 않는다. 다른 논문의 시공간 부피 개선율을 이 프로젝트의 logical step 단축률과 직접 비교하지 않는다.
