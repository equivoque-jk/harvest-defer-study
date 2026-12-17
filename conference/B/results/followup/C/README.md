# 실험 C 결과 읽기

[실험 C 보고서](../../../reports/B_experiment_C.md) · [통합 보고서](../../../reports/B_expanded_v2.md) · [실행 명령](../../../RUNBOOK_v2.md) · [개정 계획서](../../../plans/C_layout_orientation_v2.md)

## 방향과 분모

O는 원래 data patch 배열이고 T는 가로·세로 patch 수를 교환해 같은 preset으로 다시 생성한 배열이다. QPY, 논리 qubit ID와 DAG는 같지만 물리 좌표와 포트 상대 위치는 바뀔 수 있다. Compact·spaced는 별도 preset이다. 공급 모드는 U(무제한), F1·F5(위쪽 포트 3개, 최초 충전, 각각 cooldown 1·5)로 구분한다.

[master manifest](manifest.json)는 [U](phases/U/manifest.json), [F1](phases/F1/manifest.json), [F5](phases/F5/manifest.json) 세 파일의 해시와 순서를 고정한다. 각 하위 manifest의 `cases`는 T의 새 입력 조건, `reference_links`는 O의 원본 A1/B 두 정책 실행과 해시다. 동일한 실행은 다른 방향의 새 관측으로 세지 않는다.

## 주요 파일

| 파일 | 단위와 해석 |
| --- | --- |
| [runs.csv](runs.csv) | 2,520회 정책 실행. `raw_file`은 `conference/B` 기준 경로다. `source`가 A1 또는 B이면 O에 연결한 실행, C이면 T 신규 실행이다. |
| [summary.csv](summary.csv) | 1,260개 방향별 정책 비교 쌍. D가 양수이면 criticality가 빠르고 음수이면 congestion이 빠르다. |
| [orientation_pairs.csv](orientation_pairs.csv) | 630개 방향 비교 단위. O·T의 네 시간, D와 R, T−O 격차 변화, 유효 상태, 조건·DAG·자원 참조를 기록한다. |
| [by_group.csv](by_group.csv) | 공급별, 계열별, 규모별, 배치별 집계. `axis`가 다르면 같은 관측을 다른 기준으로 묶은 것이다. `reversal_pct`는 전체 유효 단위, `reversal_pct_both_nontie`는 양쪽 비동률 단위를 분모로 사용한다. |
| [transition.csv](transition.csv) | 행 O, 열 T의 3×3 전이표. 0개인 칸도 포함한다. `axis=all`은 각 공급에서 210개 단위다. |
| [QFT](qft_grid.csv) 및 [QAOA](qaoa_seeds.csv) | QFT는 다섯 폭별 고정 회로, QAOA는 다섯 폭별 20개 seed를 동일 입력끼리 대응한다. [분포 요약](qaoa_by_width_layout.csv)과 연결한다. |
| [공급 간 동일 입력 비교](supply_orientation_overlap.csv) | 하나의 입력·배치에서 U·F1·F5 각각의 방향 전이와 격차 변화를 나란히 둔 탐색 분석. |
| [layout_map.json](layout_map.json) / [layout_resources.csv](layout_resources.csv) | 여섯 폭 × 두 preset × 두 방향의 실제 물리 좌표, patch·terminal·포트, 입구 cell 및 그래프와 연결 성분. 폭·높이는 물리 격자 단위이며 `n,m`은 patch 배열이다. |
| [resource_steps.jsonl.gz](resource_steps.jsonl.gz) | run ID, 0부터 세는 step별로 확정 route들의 중복 없는 사용 cell 수, 접근 가능 cell 수와 비율을 기록한다. [그룹 집계](use_by_group.csv)의 실행 균등평균 및 총 cell 용량 기준 비율을 구분한다. |
| [divergence.csv](divergence.csv) | 한 방향 안에서 두 정책이 처음으로 서로 다른 대상을 미룬 step, 실제 완료 ID 집합의 차이, 사용 자원 차이를 기록한다. `t_port_same`·`t_route_same`은 완료 집합이 같은 step의 포트·실제 route 차이다. 빈 값은 사건 미관측을 뜻하며 `valid`와 함께 본다. [분기 집계](divergence_counts.csv) |
| [f5_by_remainder.csv](f5_by_remainder.csv) | 네 실행의 진행·공급 전제를 확인한 뒤 $r=(N-1)\bmod 3$에 따라 분류한다. `positive`는 1과 2 행을 합한 것이다. |
| [사례 선정·증거](cases/index.csv) | QFT 24q 두 preset의 U, QAOA 최대 엄격한 역전과 우세 유지 대조의 최초 충돌·후속 완료 기록. [연산별 방향 비교](cases/operation_comparison.csv) |
| [failures.csv](failures.csv) / [최종 검산](preservation_check.json) | 실패와 성능 수치를 구분하며, 이전 자료 해시, raw, 유효 분모, step 합계와 파일럿 재현성을 검사한다. |

`reversal`은 D의 부호가 양수에서 음수 또는 음수에서 양수로 바뀐 경우다. `emerged`는 동률에서 차이가 생긴 경우, `disappeared`는 차이가 사라진 경우다. `both_tied`와 `retained`는 각각 양쪽 동률, 양쪽에서 같은 정책 우세다. 0인 분모는 비율을 산출하지 않는다.

정사각형 검증의 126개 구조 대조, 대표 재실행 24회, 직사각형 파일럿 96회는 630개의 방향 비교에서 제외한다. [기존 결과와 ABC 통합 집계](integrated_evidence.json)도 재사용된 run ID를 신규 실행 수와 분리한다.
