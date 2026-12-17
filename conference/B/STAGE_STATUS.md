# B 연구 상태

## 확장 실험

- **확장 실험 완료.** [보고서](reports/B_expanded.md) · [고정 manifest](results/expanded/main/manifest.json) · [진행 기록](results/expanded/main/progress.json)
- 6개 계열, 12·16·20·24·32·40큐비트, 서로 다른 PCB 구조 264개를 사용했다. 확장 pilot 16쌍 완료 후 본 배치 1,056쌍을 실행했다. 2,112회 모두 완료했고 실패·timeout·미완료는 0회였다. 본 배치는 29분 49초가 걸렸다.
- 개선 320쌍, 동일 654쌍, 악화 82쌍. 모든 쌍의 평균 개선율은 +0.85%, 계열·규모 균등 가중 시 +0.45%였다. [비교표](results/expanded/main/summary.csv) · [집계](results/expanded/main/summary.json) · [사례](results/expanded/main/case_evidence.json)
- 기존 자료 1,355개의 SHA-256과 확장 run별 raw 해시를 검증했다. 테스트 51개가 통과했다. 확장 실험 시간은 진단 계측을 포함한다. [검산](results/expanded/main/checks.json) · [테스트](results/expanded/final_tests.log) · [재현 명령](RUNBOOK.md)

## 기존 16쌍

- **P0–P7 및 E0–E4 완료.** 보고서는 [reports/B_results.md](reports/B_results.md)에 있다.
- 기준 커밋 `05b260e08f0199a8159219f9678ebd8fb0d55a39`에서 `harvest/`의 로컬 정책 변경을 적용했다. [재현용 패치](harvest-defer.patch)
- 6개 원본 baseline 조건과 신규 congestion이 바이트 단위로 일치했다. 재실행에서는 필터링·rerouting 실패 시 ID 대응, shadow 계측, 실패 집계 검증을 추가해 테스트 48개가 통과했다. [검증 로그](results/replay/baseline/tests.log)
- Pilot 12쌍 완료 후 대표 16쌍을 고정했다. 본 배치 진단 32회와 별도 timing 96회가 모두 유효하게 완료됐다. 개선 3쌍, 동일 12쌍, 악화 1쌍이며, 실패·timeout·미완료는 0회다.
- 동일 makespan과 선택 분기, 개선, 악화, 초기 동시 실행 감소 사례를 원자료에 연결했다. 결론의 적용 범위는 고정 layout과 현 PCB·공급 모형이다.
- 본 배치 checkpoint 재사용과 별도 1초 timeout·재시도 보존을 확인했다. 검증한 명령은 [RUNBOOK.md](RUNBOOK.md)에 있다.
- 재실행 완료. 새 폴더에서 pilot 24회, 본 배치 128회를 다시 실행했다. 본 배치의 진단 연산 2,344건과 drop 1,429건을 검산했다. 두 배치의 결과표와 선택 이력이 일치했다. [검산 결과](results/replay/comparison.json)
- 분석기의 실패 CSV 저장 오류를 수정했다. 별도 1초 timeout 2건 모두 makespan 공란, 유효 쌍 0개로 집계했다. [실패 표](results/replay/timeout_fresh/failures.csv)
- [고정 manifest](manifest.json) · [배치 상태](results/main/progress.json) · [결과 표](results/main/summary.csv) · [실행별 기록](results/main/runs) · [도표](reports/figures)
