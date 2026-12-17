# 연구 상태

**2026-12-17 · 검토·이관 자료 v1.0.1-g2c · 원자료 v1.0.0-g2c** · [첫 화면](README.md) · [변경 이력](CHANGELOG.md) · [이관](02_transfer/README.md)

| 범위 | 상태 | 판단 근거 |
| --- | --- | --- |
| 초기 16쌍, 확장 1,056쌍 | 완료 | [초기](conference/B/reports/B_results.md), [확장](conference/B/reports/B_expanded.md) |
| A, B, C | 완료 | [항등회전·공급·배치 통합 보고서](conference/B/reports/B_expanded_v3.md) |
| D, E | 완료 | [세 판단 기준 분리](conference/B/reports/B_experiment_D.md), [통제된 합성 회로](conference/B/reports/B_experiment_E.md) |
| F | 완료 | [P3에서 잎 하나만 남는 선택 교정](conference/B/reports/B_experiment_F.md) |
| G0, G1 | 완료 | [기준 상태 재현과 최초 중심 선택](conference/B/reports/B_experiment_G.md) |
| G2 | 완료 | [후속 한 곳을 바꾼 3,735건](conference/B/reports/B_experiment_G2.md) |
| G2b | 완료 | [한 step 가상 배선](conference/B/reports/B_experiment_G2b.md) |
| G2c | 완료 | [중심 보호 빈도 및 임계값](conference/B/reports/B_experiment_G2c.md) |
| G2d | **1안 검토 완료, 미실행** | [큰 손실 사건의 특성](conference/B/plans/G2d_large_loss_characteristics.md). 새 손실 경계, 발생 수, 위험 모형 성능 미산출 |
| G3 및 후속 반복 정책 | 미실행 | [최초 개입에 대한 원안](conference/B/plans/G_center_vs_leaves.md#L186). 후속 한 곳과 전체 반복 적용은 별도 평가가 필요하다. |

## 다음 검토에서 구별할 것

- 기존 CL과 KCL을 각각 끝까지 적용한 시간, F의 반복 교정 효과, G의 한 번 개입은 서로 다른 비교다. 각 연구의 기준 정책과 분모를 먼저 확인한다.
- D에서 고정한 0.25 step은 A의 예상 이득에 대한 전환 기준이다. 실제 큰 손실의 경계는 G2d에서 D 자료로 결정할 예정이다.
- F NEW는 F에서 새로 확보한 표본이며 G에서 여러 차례 열람했다. G2b와 G2c는 기존 자료 재검토로 해석한다.
- [실험 논의](03_research_notes/discussion_notes.md)와 [연구 계획](03_research_notes/experiment_roadmap.md)에서 다음 질문을 확인한다. 기존 `STAGE_STATUS`와 `RUNBOOK`은 작성 시점의 기록이다.
