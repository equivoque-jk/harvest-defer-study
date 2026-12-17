# 실험 F 자료와 재현 방법

[계획서 2판](../../../plans/F_p3_criticality_v2.md) · [결과 보고서](../../../reports/B_experiment_F.md) · [실행 코드](../../../experiment_f/) · [D 실행본에서 변경한 부분](../../../experiment_f/harvest-F.patch)

## 먼저 볼 파일

| 자료 | 읽는 방법 |
| --- | --- |
| [primary.json](primary.json) | 신규 F1의 주 평균과 회로 단위 95% bootstrap 구간, 두 계열의 여섯 정책 평균, 채택 기준별 결과 |
| [summary.csv](summary.csv) · [by_group.csv](by_group.csv) | 블록·공급·계열 집계와 세부 분석. `axis=all`로 전체를, `axis=triggered`로 기존 KCL에서 기회가 있던 조건만 본다. |
| [makespans.csv](makespans.csv) · [contrasts.csv](contrasts.csv) | 조건마다 각 정책의 종료 시간과 짝지은 차이. E3·E3t에서 실행하지 않은 정책은 빈칸이다. |
| [circuit_effects.csv](circuit_effects.csv) · [circuit_summary.csv](circuit_summary.csv) | 같은 회로의 compact 및 spaced 차이와 두 배치의 부호 일치 |
| [divergence.csv](divergence.csv) | 기준 정책과 처음 갈린 상태, 일회형이 사용한 뒤 처음 다시 적격이 된 상태(`next_`), 길이 격차와 실행 집합 |
| [opportunities.csv](opportunities.csv) | 두 신규 정책의 실제 P3 사건. `eligible`은 가상 KCL로 잎 하나만 남는 경우, `applied`는 실제 개입이다. |
| [f2_checks.csv](f2_checks.csv) | F2에서 두 신규 정책의 실제 스케줄이 비교 대상 KCL 또는 CKL과 같은지 확인한 결과 |
| [cases/index.csv](cases/index.csv) · [cases/first_window.csv](cases/first_window.csv) | 계획서의 고정 사례와 신규 대표 사례, 첫 교정 부근의 경로 선택 및 포트 사용 기록 |
| [사후 사례 그림](e3_example/schedule.png) · [step 8 경로](e3_example/routes.json) | 기존 E3 F1에서 반복형이 KCL보다 늦은 유일한 조건을 검증 후 선정했다. 주 평가에는 포함하지 않는다. |
| [runs.csv](runs.csv) · [failures.csv](failures.csv) | 본 집계의 정책별 실행과 미완료 내역. 원자료 경로는 `conference/B` 기준이며 SHA-256이 있다. |
| [audit.json](audit.json) · [preservation_check.json](preservation_check.json) | 별도 집계 검산 및 기존 연구 자료의 바이트 보존 기록 |

KCL-P3-1은 최초 적격 사건에서만 교정하고 KCL-P3는 매번 교정한다. `G_1`은 KCL 시간에서 일회형 시간을, `G_plus`는 일회형 시간에서 반복형 시간을, `G_R`은 KCL 시간에서 반복형 시간을 뺀 값이다. `repeat_vs_CL`은 CL에서 반복형으로 바꿀 때의 단축량이다. 모든 차이는 양수가 오른쪽 정책의 이득이다. 입력마다 효과를 구한 뒤 같은 조건에 같은 가중치를 준다. 주 평가는 신규 F1 두 계열·두 규모의 80회로, 160조건으로 제한한다.

## 실행 기록과 식별자

- [연결표](reference_links.csv)와 [기존 입력](prior_grid.json)은 기존 B의 CL·KCL, D2의 CK·CKL, E3와 E3t의 KCL·CKL을 원래 경로로 연결한다. `source`와 `original_policy`로 보관본의 실제 정책명을 확인한다. 원자료의 `criticality`는 정책 이름으로 쓰이면 KCL을, 결정 안에서는 기존 KCL이 지목한 연산 번호를 의미한다.
- [파일럿 명세](pilot/manifest.json), [기존 표본 명세](prior/manifest.json), [신규 표본 명세](new/manifest.json)를 따로 동결했다. `pair_id`는 같은 입력·배치·공급, `run_id`는 단계와 정책까지 포함한 실행이다. 새 입력은 [new_grid.json](new_grid.json)과 [input_checks.csv](input_checks.csv)에서 seed별로 확인한다.
- 각 단계의 `runs.csv`는 그 단계에서 새로 계산한 실행만 담는다. 기준 기록의 P3 수·교정 횟수 등 일부 필드는 원본에 없어서 비어 있다. 비교에는 [divergence.csv](divergence.csv)에서 실제 KCL 궤적을 재구성한 값을 사용한다. `mode`·`tier`는 E에서 정의한 후속 연산 구성과 선별 등급이다.
- 각 `raw_file`은 gzip JSON이다. `operations`, `criticalities`, `admission`, `packing`, `schedule`은 연산, 남은 사슬 길이, 공급 및 배선 이력을 담는다. `decisions`의 `chosen`은 실제 drop이다. 신규 정책에서만 들어간 `shadow`는 가상 첫째·둘째 선택, 잔여 점수, 적격·발동 여부와 누적 횟수를 담으며 공통 이력 해시에 포함되지 않는다. `drop_index`는 step마다 0으로 시작한다.
- [단위 검사](unit_checks.json)와 [관측기 검사](observer_checks.json)는 별도다. [파일럿 대조](pilot/control_matches.csv)는 기존 정책 72개를 보관본과, [본 실행 대조](prior/control_matches.csv)는 신규 정책 40개를 파일럿과 비교한다. 검증 요약은 [파일럿](pilot/validation.json), [기존 표본](prior/validation.json), [신규 표본](new/validation.json)에 있다.
- [기존 파일 목록](preserved_sha256.json)의 보존 범위는 기존 Harvest 소스·연구 코드·실험 자료·입력·계획서·보고서와 B 작업 폴더 최상위 일반 파일이다. 보존 검사 코드는 [preserve_f.py](../../../experiment_f/preserve_f.py)에 있다.

## 보관된 스케줄 검산 및 분석 재생성

기존 `conference/B` 경로와 가상환경에서 다음 명령을 사용한다. 원본 D·E·B 기록과 당시 코드 해시가 필요하다. 검산 명령은 기존 스케줄을 읽고 분석과 검증 파일을 재생성한다. 첫 실행 당시 측정 시간과 메모리는 기록된 값으로 유지한다.

```sh
source experiment_f/env.sh
.venv/bin/python -B experiment_f/validate_f.py pilot --workers 3
.venv/bin/python -B experiment_f/validate_f.py prior --workers 6
.venv/bin/python -B experiment_f/validate_f.py new --workers 6
.venv/bin/python -B experiment_f/analysis_f.py --prior
.venv/bin/python -B experiment_f/analysis_f.py
.venv/bin/python -B experiment_f/split_f.py
.venv/bin/python -B experiment_f/cases_f.py
.venv/bin/python -B experiment_f/render_f.py
.venv/bin/python -B experiment_f/e3_example_f.py
.venv/bin/python -B experiment_f/audit_f.py
.venv/bin/python -B experiment_f/preserve_f.py after
```

## 전체 스케줄을 처음부터 생성할 때

기존 B 환경과 D·E 결과, 계획서 및 F 코드를 갖춘 별도 작업 사본에서 시작한다. 해당 사본의 F 결과 폴더에는 동결 파일이 없어야 한다. [의존성 목록](../../../requirements.lock)과 실행 명세의 Python·패키지·스레드 설정을 참조한다. 한국어 그림은 macOS의 Apple SD Gothic Neo를 사용한다. 최초 보관본에서 따로 실행했던 관측기 및 단위 검사 명령을 `checks_f.py`로 묶었다.

```sh
source experiment_f/env.sh
.venv/bin/python -B experiment_f/preserve_f.py before
.venv/bin/python -B experiment_f/build_f.py
.venv/bin/python -B experiment_f/common_f.py
.venv/bin/python -B experiment_f/checks_f.py
.venv/bin/python -B experiment_f/run_f.py start pilot
.venv/bin/python -B experiment_f/validate_f.py pilot --workers 3
.venv/bin/python -B experiment_f/run_f.py start prior --workers 6
.venv/bin/python -B experiment_f/validate_f.py prior --workers 6
.venv/bin/python -B experiment_f/analysis_f.py --prior
.venv/bin/python -B experiment_f/generate_f.py
.venv/bin/python -B experiment_f/lock_f.py
.venv/bin/python -B experiment_f/run_f.py start new --workers 6
.venv/bin/python -B experiment_f/validate_f.py new --workers 6
```

마지막으로 위의 `analysis_f.py`부터 `preserve_f.py after`까지 실행한다. 파일럿의 20조건, 기존 1,688조건 및 신규 320조건은 명세별로 나뉜다. `--prior` 분석은 기존 자료만 정리해 `prior_summary/`에 둔다. 중단된 작업은 입력·코드 및 환경 해시가 유지되는 경우 `run_f.py resume prior` 또는 `run_f.py resume new`로 재개한다. 검증 오류가 난 실행은 원인 확인 후 별도 명세로 다시 시작한다.

동결 시각, QPY 직렬화, 프로세스 ID와 실행 ID는 새 실행에서 달라질 수 있다. 재현 비교는 원래 seed·계열·폭·배치·공급·정책으로 대응하고 A1 연산·배선 그래프·실제 의사결정·완료 스케줄을 대조한다. 전체 작업은 동일한 논리 비용 모형을 사용하며 물리 장치 실행은 포함하지 않는다.

[신규 평가 직전 코드 목록](analysis_lock.json)은 통계·사례 선정·정책·검증 코드를 포함한다. 그 뒤에 추가한 `lock_f.py`는 당시의 명세 검사 및 저장 명령을 재현한다. `render_f.py`는 원래 그림의 수치나 계산을 바꾸지 않고 제목 열 너비와 한글 폰트에 없는 빼기 기호를 조정한다. `e3_example_f.py`는 사후 선정한 기존 E3 설명용 사례만 그린다. `split_f.py`는 [D의 최초 분기 57조건과 이후 64조건](first_split.csv)을 분리하고 신규 표본의 최초 길이 유형을 따로 집계한다.
