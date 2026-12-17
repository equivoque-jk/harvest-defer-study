# 실행 안내 2판 · Harvest 두 defer 정책 비교

[최종 통합 보고서](reports/B_expanded_v2.md) · [완료 상태](STAGE_STATUS_v2.md) · [초판 실행 안내](RUNBOOK.md)

## 1. 어느 기록을 읽을 것인가

| 질문 | 결과 및 재현 안내 |
| --- | --- |
| 기존 정책과 진단 계측이 일치하는가? | [기준 감사](docs/baseline_audit.md), [초기 실험 및 재실행](reports/B_results.md), [확장 기준](reports/B_expanded.md) |
| 정확한 0 회전을 제거하면? | [A 재현 명령](results/followup/A/README.md), [A 데이터](results/followup/A/summary.csv) |
| 같은 유한 factory에서 공급 간격을 바꾸면? | [B 재현 명령](results/followup/B/README.md), [B 공급 비교](results/followup/B/paired_grid.csv) |
| 배열 방향을 바꾸면? | [C 보고서](reports/B_experiment_C.md), [C 방향 비교](results/followup/C/orientation_pairs.csv), [C 원자료 사전](results/followup/C/README.md) |
| 어느 단계에서 같은 실행을 다시 사용했는가? | [통합 집계](results/followup/C/integrated_stage_results.csv), [출처 검산](results/followup/C/integrated_evidence.json) |

## 2. 공통 작업 환경

아래 예시는 `conference/B` 기준이다. 작업 시 사용한 macOS 환경과 [잠금 파일](requirements.lock), 각 실행 명세의 코드·환경 지문이 일치해야 한다. Git checkout의 HEAD와 로컬 변경 파일을 함께 사용했다. 상위 프로젝트나 Harvest checkout을 초기화할 필요가 없다.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH=harvest/src:study
export MPLCONFIGDIR=.mplconfig XDG_CACHE_HOME=.cache
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
```

초기·확장 실험을 재현할 때는 [초판 명령](RUNBOOK.md)을, A·B는 각 단계의 안내를 따른다. 보관된 파일에 독립 재현본을 덮어쓰지 않는다. C는 기존 A1·B의 manifest·환경·raw 해시를 대조해 같은 입력과 원래 방향을 확보한다.

## 3. C를 별도 출력 경로에서 처음부터 실행하기

재현할 때는 비어 있는 새 경로를 사용한다. A와 B는 보관된 자료를 그대로 기준으로 쓴다. 새 C manifest에는 생성 시각, 출력 경로 및 보존 목록이 반영되므로 원래 C와 run ID가 달라질 수 있다.

```sh
export HARVEST_C_OUTPUT=results/followup/replay_C
.venv/bin/python study/orientation_batch.py freeze square
.venv/bin/python study/orientation_batch.py execute square
.venv/bin/python study/orientation_pilot.py square
.venv/bin/python study/orientation_batch.py freeze pilot
.venv/bin/python study/orientation_batch.py execute pilot
.venv/bin/python study/orientation_pilot.py pilot
.venv/bin/python study/orientation_batch.py freeze main
.venv/bin/python study/orientation_batch.py execute main
```

첫 단계에서 보호할 파일을 기록하고 24개 실제 배치를 구성한다. 정사각형 구조 비교 126건과 대표 재실행 24회를 확인한 뒤 직사각형 파일럿 96회를 검증한다. 본 실행은 U·F1·F5의 세 명세를 먼저 고정하고 U → F1 → F5 순으로 각 420회를 수행한다. 원래 실험은 worker 6개, 실행당 600초 제한, 세 배치 시간 한도 합계 18,200초를 설정했다. 파일럿·정사각형은 worker 1개였다. 장시간 실행에는 macOS `/usr/bin/caffeinate -i`를 사용할 수 있다.

실행 중단 후에는 같은 환경에서 해당 `execute`를 다시 호출한다. runner가 완료된 기록의 해시를 검증하고 누락분을 이어간다. 개별 timeout·실패는 원자료와 시도 번호를 보존하고 원인 확인 후 `--retry-failed`로 재시도한다. 검증 실패나 예산 소진을 완료로 해석하지 않는다.

## 4. C 분석·그림·최종 수치 재생성

기본 경로는 `results/followup/C`다. 재현본에서는 3절의 환경 변수를 유지한다. 아래 명령은 선택한 경로의 파생 파일을 다시 쓰며, 스케줄링 원자료는 바꾸지 않는다. 실제 배치에서 각 디렉터리의 `progress.json`과 `main.log`를 통해 단계 완료를 확인할 수 있다.

```sh
.venv/bin/python study/orientation_analysis.py
.venv/bin/python study/orientation_tables.py
.venv/bin/python study/orientation_cases.py --root "${HARVEST_C_OUTPUT:-results/followup/C}"
.venv/bin/python study/plot_orientation.py
.venv/bin/python study/integrated_orientation.py
.venv/bin/python study/orientation_audit.py
```

`orientation_analysis.py --follow`는 본 실행 도중에도 체크포인트가 생성된 쌍부터 읽는다. 각 step의 실제 사용 cell 수 합과 비율은 압축 JSONL에 기록한다. 분석 스크립트가 종료된 후 표·그림을 생성한다. 개별 사례 그림은 저장된 성공 route·공통 후보와 실제 좌표를 그린 결과다. 모든 수치와 보존 파일을 확인하는 마지막 검산은 완주한 이 배치의 유효 분모를 전제로 한다.

## 5. 테스트와 검산

```sh
.venv/bin/python -m pytest -p no:cacheprovider -q study/test_orientation*.py study/test_supply*.py study/test_identity*.py study/test_expanded.py study/test_policy.py study/test_analysis.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
```

[정사각형 대조](results/followup/C/square/validation.json), [파일럿](results/followup/C/pilot/validation.json), [보호 파일 해시 목록](results/followup/C/preserved_sha256.json), [C 최종 검산](results/followup/C/preservation_check.json)을 함께 확인한다. 초기·확장·A·B의 원본 보고서, 소스, 과거 ZIP은 그대로 둔다.
