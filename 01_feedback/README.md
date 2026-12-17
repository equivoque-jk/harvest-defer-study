# Harvest 연구 피드백 가이드

**[처음 읽을 문서 · 연구 동기, 실험 흐름도, G2c까지의 결론](../README.md)**

**어떤 연산을 지금 미뤄야 회로 전체가 일찍 끝날까?** 겹치는 경로를 많이 비우는 선택과 긴 의존 사슬을 살리는 선택이 충돌하는 순간을 조사했다. 이 폴더는 처음 읽는 리뷰어가 연구 질문부터 원래 결과표까지 찾아갈 수 있도록 구성했다.

**2026-12-17 기준**　초기 비교부터 G2c까지 완료했다. [G2d 계획서 1안](../conference/B/plans/G2d_large_loss_characteristics.md)은 검토를 마쳤고 파일럿과 본 분석은 아직 실행하지 않았다. 큰 손실 경계, 방향별 건수, 새 위험 모형의 성능은 아직 측정하지 않았다.

## 관심사에 따라 읽기

| 검토 목적 | 먼저 읽을 문서 | 확인할 근거 |
| --- | --- | --- |
| 핵심 주장을 빠르게 파악 | [연구 개요](research_overview.md) → [주요 발견](key_findings.md) | [A–C 통합 보고서](../conference/B/reports/B_expanded_v3.md) |
| 왜 이 판단이 중요한지 검토 | [연구 동기와 실제 충돌 사례](research_motivation.md) | [D의 정책별 완주 시간](../conference/B/results/followup/D/makespans.csv) |
| 실험 사이의 연결 확인 | [초기 실험부터 G2c까지](experiment_summary.md) | 각 실험명에 연결한 상세 보고서 |
| 후속 실험에 의견 제시 | [해석 한계](limitations.md) → [열린 질문](open_questions.md) | [G2c 결과](../conference/B/reports/B_experiment_G2c.md) · [G2d 1안](../conference/B/plans/G2d_large_loss_characteristics.md) |

[그림으로 확인하기](figures/README.md) · [주요 결과 및 빈도 재집계표](key_results/README.md) · [G2d 검토 메모](../03_research_notes/future_work.md)

## 가장 받고 싶은 피드백

1. 현재 경합을 줄이는 판단과 긴 사슬을 보호하는 판단의 효과를 어디까지 분리했다고 볼 수 있는가?
2. 한 시점에서 유리한 선택이 전체 정책의 차이를 설명하려면 어떤 대조가 더 필요한가?
3. G2d에서 큰 손실의 특성을 분석할 때 선택 편향과 소수 회로 집중을 어떻게 다뤄야 하는가?

의견에는 **근거 파일과 표 → 문제되는 주장 → 결론에 미치는 영향 → 최소한의 확인 방법**을 함께 남겨 주면 좋다. 예를 들어 “G2c 2절의 0.5는 F NEW에서 가장 높은 평균이지만 D에서 정한 기준은 0.25였다. 0.5는 탐색 결과로만 표시해야 한다”와 같이 작성할 수 있다.

## AI로 검토할 때

[한국어 요청문](feedback_prompt_KO.md) 또는 [English review prompt](feedback_prompt_EN.md)를 복사한다. 피드백 ZIP을 첨부하거나 공개 저장소를 연결한 뒤 요청문을 전달한다. 문서 안의 경로는 저장소 구조를 기준으로 한다. 피드백 ZIP에는 핵심 표와 그림이 들어 있고, 보고서가 참조하는 대용량 실행 원본은 실험 이관 자료에서 별도로 제공한다. 원자료를 열지 못했다면 해당 검증이 남아 있음을 밝혀야 한다.
