# 변경 이력

## 2026-12-26

- [후속 실험](followup/README.md)을 추가했다. Greedy로 배정한 뒤 막힌 경로를 고치는 결합안이 새 회로 40개에서 총 timestep을 12.6% 줄였다.
- 어떤 scheduler도 넘을 수 없는 하한을 구해, 결합안이 기존 336개 조건 중 157개에서 최적임을 확인했다.
- 통합 최적화의 후보 port를 넓힌 결과와 새 회로에서의 재검증을 추가했다. 본 실험의 코드, 설정, 결과는 바꾸지 않았다.

## 2026-12-23

- 연구의 초점을 **마지막에 미룰 연산을 고르는 규칙**에서 **실행할 연산을 고르는 단계**로 옮기고, 저장소를 새 실험 중심으로 재편했다.
- 본 실험 2,016회, 입력 순서 비교 288회, 부속 실험과 compile time 측정의 결과, 코드, 기획안, 보고서를 추가했다.
- 선행 실험에서는 이번 연구의 근거로 쓴 [표 세 개](prior_study/README.md)만 남겼다. 나머지는 [v1.0.1-g2c](https://github.com/equivoque-jk/harvest-defer-study/tree/v1.0.1-g2c)에서 볼 수 있다.
- [기술 보고서](docs/technical_report.md)를 팀 공유 보고서와 같은 용어로 다시 쓰고, 선행 실험과의 연결 분석을 1.2절에 추가했다.
- HARVEST 소스를 저장소에서 빼고, 고정된 commit을 받아 해시를 확인하는 [setup_harvest.py](setup_harvest.py)로 바꿨다.

## v1.0.1-g2c · 2026-12-17

- [연구 질문과 실험 흐름](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/README.md)을 피드백 ZIP과 이관용 ZIP의 첫 문서로 통일했다. 검토본의 읽는 순서와 자료 범위는 `START_HERE.md`에서도 안내한다.
- [이관 절차](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/02_transfer/README.md)에 온라인·오프라인 경로와 검증 범위를 구분했다. [배포 체크섬](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/SHA256SUMS.txt)에는 검토본, 이관본과 기존 데이터 ZIP 네 개가 들어 있다.
- 공개 저장소에서 [기존 원자료](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c)를 그대로 사용한다. 실험 결과, 코드, 계획서와 원자료 검증 목록은 동일하다. G2d는 계획 단계다.

## v1.0.0-g2c · 2026-12-17

- 최초 실험부터 G2c까지 확정한 자료와 G2d 계획서 1안을 하나의 비공개 연구 저장소로 정리했다.
- 연구 검토 문서, 실험 요약, 한·영 검토 프롬프트와 원래의 실험별 보고서를 연결했다.
- 기준 회로, 정책 구현, 회로별 결과와 독립 검산 절차를 상대 경로로 보존했다.
- 대용량 실행 기록은 네 개의 실험 묶음으로 나눴다. [배포 목록](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/02_transfer/datasets.json)과 파일별 SHA-256으로 복원 상태를 확인한다.
- 기존 실험 폴더에서 추적하던 과거 보존 파일은 원본 바이트로 보관했다. 가상환경, 개인 Git 설정, 중복 검토 패키지는 배포 대상에서 제외했다.

[실험이 이어진 배경](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/03_research_notes/research_history.md) · [진행 상태](https://github.com/equivoque-jk/harvest-defer-study/blob/v1.0.1-g2c/RESEARCH_STATUS.md)
