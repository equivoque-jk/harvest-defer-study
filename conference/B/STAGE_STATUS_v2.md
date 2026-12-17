# QUICK 학기 프로젝트 완료 상태 · 2026-12-12

[최종 통합 보고서](reports/B_expanded_v2.md) · [실행 안내 2판](RUNBOOK_v2.md) · [초판 진행 기록](STAGE_STATUS.md)

| 단계 | 실제 완료 범위 | 검증 및 근거 |
| --- | --- | --- |
| 초기 정책 검증 | 16/16쌍. 진단 실행 32회, 별도 timing 96회 | [초기 보고서](reports/B_results.md) |
| 확장 A0 | 264개 입력, 1,056/1,056쌍, 2,112회 완료 | [확장 기준](reports/B_expanded.md) |
| A 전처리 | A1 1,056/1,056쌍 신규. 48개 변경 조건, 무변경 1,008쌍의 진단 전체 일치 | [A 보고서](reports/B_experiment_A.md) · [검산](results/followup/A/preservation_check.json) |
| B 공급 | F1·F2·F3 신규 1,584/1,584쌍, A1의 F5·U 1,056쌍 연결. 2,640쌍 유효 | [B 보고서](reports/B_experiment_B.md) · [검산](results/followup/B/preservation_check.json) |
| C 구조·파일럿 | 24개 실제 배치 기록, 16q 126개 구조 대조, 대표 24회 실행과 20·24q 파일럿 96회 검증 | [공간 검증](results/followup/C/geometry_check.json) · [파일럿](results/followup/C/pilot/validation.json) |
| C 본 실행 | U→F1→F5 각 420회, T의 630/630쌍. O의 630쌍을 연결해 630개 방향 비교 전부 유효 | [C 보고서](reports/B_experiment_C.md) · [검산](results/followup/C/preservation_check.json) |
| 통합 | 초기부터 C까지의 신규 본 실험 진단 8,684회. A·B·C 신규 6,540회 포함. 중복 run ID 없음 | [단계별 근거](results/followup/C/integrated_evidence.json) |

C 단계에서 보호한 기존 파일 24,503개는 모두 SHA-256이 일치했다. 신규 본 실행 1,260회는 추가 시도·실패·timeout·누락 0건이었다. C의 배치 실행 시간은 U 16분 28초, F1 2분 23초, F5 1분 40초로 합계 20분 32초였다(개별 및 합계에서 각각 반올림). 통합 테스트 161개 통과, A의 작은 sparse 연산자 검사에서 SciPy 형식 경고 6건이 있었다.

## 해석 범위

정해진 A·B·C 본 실험에서 빠진 조건은 없다. F5는 양쪽 비동률인 C 방향 비교가 0개여서 해당 분모의 역전율을 산출하지 않았다. 이것은 누락된 데이터와 구분된다.

측정은 기존 Harvest의 추상 PCB 단위 작업모형에 한정된다. 포트 경계와 qubit mapping의 영향 분리, 실제 회전 합성 비용, 새 정책 설계 및 검증은 이번에 측정한 범위 밖이다.
