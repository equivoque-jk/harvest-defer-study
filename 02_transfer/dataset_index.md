# 배포 자료 목록

[이관용 ZIP v1.0.1-g2c](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/Harvest_Transfer_G2c.zip) · [원자료 v1.0.0-g2c](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c) · [기계 판독용 목록](datasets.json) · [파일별 SHA-256](inventory.tsv.gz) · [복원 명령](README.md)

## 저장 위치

| 묶음 | 파일 수 | ZIP 바이트 | 포함 범위 |
| --- | ---: | ---: | --- |
| Git에 보존한 실험 파일 | 3,851 | — | 실행 코드, 원래 계획과 보고서, QPY 입력, 그림, 핵심 표와 검산 기록 |
| [Data_01_Baseline.zip](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_01_Baseline.zip) | 7,679 | 578,285,243 | 초기·확장·파일럿·진단·재현 및 과거 보존 명세의 예외 파일 |
| [Data_02_ABC.zip](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_02_ABC.zip) | 20,395 | 1,379,991,886 | 전처리, 공급, 배치 변경 전후 실행 및 step별 자원 기록 |
| [Data_03_DEF.zip](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_03_DEF.zip) | 51,212 | 1,039,351,359 | 판단 기준 분리, 합성 회로와 P3 교정의 원래 실행 |
| [Data_04_G.zip](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_04_G.zip) | 21,186 | 1,581,013,339 | G0·G1, G2와 G2b의 분기·완주 자료. Git의 G2c와 합쳐 검산 및 G2d 준비 가능 |

이관본과 데이터 ZIP 4개에 보존한 실험 자료는 총 **104,323개 파일, 5,166,879,142바이트**다. 파일 경로는 저장소 루트에서 시작한다. 본문에 있는 일부 원본 상대 링크는 해당 ZIP을 복원한 후 로컬에서 열린다.

## 확인 방법

- [배포 파일 체크섬](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/SHA256SUMS.txt)은 피드백 ZIP, 이관용 ZIP과 데이터 ZIP 네 개의 SHA-256을 담는다. GitHub 자동 생성 소스 압축 파일은 별도다.
- `inventory.tsv.gz`는 UTF-8의 탭 구분 표다. `path`는 복원할 상대 경로, `bytes`와 `sha256`은 원본 바이트 수와 검증값, `asset`은 `git` 또는 데이터 ZIP 이름이다.
- 다운로드 도구는 보존 목록에 포함된 파일을 확인한다. 다른 파일이 로컬에 추가되어도 삭제하지 않는다. 원래 파일에 변경이 있으면 해당 위치에서 중단한다.
- 개인 환경과 과거 공유본을 복제하지 않는다. 단, G2b가 기록한 과거 103,425개 파일과 대조할 수 있도록 `Harvest_B_Chat_2026-12-11.zip`과 기존 캐시 54개는 01에 포함했다. 이 예외 파일들은 이전 자료 보존 검증용이며 새 환경의 의존 패키지는 [별도로 설치](setup_guide.md)한다.
- 기준표와 기존 명세는 다른 컴퓨터에서도 바이트를 보존하도록 Git 줄바꿈 변환을 껐다. 과거 로그와 명세의 기기별 경로는 실행 당시 기록이다. 새 작업에는 상대 경로를 쓴다.
