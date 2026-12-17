# 실험 G0·G1 재현 및 자료 안내

[계획서 2판](../../../plans/G_center_vs_leaves_v2.md) · [결과 보고서](../../../reports/B_experiment_G.md) · [실행 코드](../../../experiment_g/) · [F에서 바꾼 부분](../../../experiment_g/harvest-G.patch)

## 어디서 무엇을 확인하나

| 질문 | 자료 |
| --- | --- |
| 전체 결론과 집단별 단축량 | [주요 수치](primary.json), [요약표](summary.csv), [세부 집계](by_group.csv), [개선 상한](oracle.csv) |
| 특정 입력에서 두 행동을 비교한 결과 | [2,008조건의 대응표](pairs.csv), [실제 개입 1,033건](G1/divergence.csv), [실행 경로 목록](runs.csv) |
| 같은 회로의 배치별 결과 | [회로별 대조](circuit_effects.csv), [배치별 부호 일치 수](circuit_summary.csv) |
| 대표 사례의 상태와 시간 | [사례 목록](cases/index.csv), [개입 주변의 기록](cases/first_window.csv), [E3t 대응 사례](cases/e3t_pairs.csv) |
| 기존 기록 재현과 대상 검출 | [기준 기록 연결](reference_links.csv), [선정 근거](source_events.csv), [G0 검출 목록](G0/detected.csv) |
| 입력과 실행 시점 | [입력과 전체 사건](grid.json), [파일럿](pilot/manifest.json), [G0](G0/manifest.json), [G1](G1/manifest.json) |
| 결과 검산 | [단위 검사](unit_checks.json), [관측기 검사](observer_checks.json), [독립 검산](audit.json), [이전 자료 보존](preservation_check.json) |

### 표의 단위와 부호

- A는 KCL-P3가 실행할 중심, BC는 그 중심과 각각 충돌하지만 서로 겹치지 않는 두 잎이다. G1에서 한 번만 A 대신 BC를 확정한다. 다음 step부터는 두 실행 모두 각자의 실제 상태에서 KCL-P3를 적용한다.
- `Y=T_A-T_BC`는 양수가 BC 승, 음수가 A 승이다. `exposed=0`이면 개입할 기회가 없으므로 `T_BC`, `Y`, 대안 실행 ID는 비어 있다. 최초 대상에서만 바꾸는 규칙의 효과 `gain`은 해당 조건에서 0이다. `ties`는 실제로 두 번 완주해 동률이 된 조건만 센다.
- `mean_exposed`는 대상 조건에서의 평균, `mean_gain`은 대상 없음까지 포함한 전체 조건의 평균 단축량이다. `X`와 `Z`는 각 양수와 음수 차이의 절댓값을 따로 합친 값이다. `oracle_all`은 더 빠른 한 가지 고정 행동보다 각 입력에서 완벽하게 선택할 때 추가로 줄일 수 있는 최대 step 수의 전체 평균이다. `oracle_exposed`는 노출 조건에서의 상한이다.
- `D`는 기존 인덱스 0–19, `NEW`는 **이미 실험 F에서 쓴** 인덱스 20–39다. `BENCH`는 두 집단의 종합 요약이며 세 행을 합산하면 중복이 생긴다. `family=*`는 계열을 합친 행이다. `E3`·`E3t`는 합성 회로다. `gap`은 E의 입력 설계값, `center_gap`은 실제 개입 직전의 사슬 길이 차이다.
- `pair_id`는 F의 입력·배치·공급에 대한 원래 식별자다. `source_run_id`가 F 원본, `baseline_run_id`가 G0, `alternative_run_id`가 G1이다. 사건의 `step`과 `idx`는 모두 0부터 센다. `idx`는 회로 실행 전체의 drop 순번, `ordinal`은 조건 안에서 중심 보호에 성공한 사건의 1부터 시작하는 순번이다.
- 상대 경로는 모두 `conference/B`를 기준으로 한다. `runs.csv`에서 원하는 ID의 `raw_file`을 찾고 gzip JSON을 열면 `admission`, `packing`, `decisions`, `schedule`, `factory` 및 `g`를 확인할 수 있다. `g.first`는 각 drop 발생 step의 최초 상태 목록이다. 여기에 간선·셀·terminal을 저장한다. `qualifies`가 G의 대상 판정이고 `forced`가 실제 개입 여부다. `decisions[].shadow`는 F의 원래 계산이다. 같은 필드의 `eligible`과 G 대상을 구분한다.

### 실행과 재개

`conference/B`의 기존 가상환경에서 실행한다. [의존성](../../../requirements.lock)과 각 명세에 기록된 환경을 사용하며 그림에는 macOS의 Apple SD Gothic Neo가 필요하다. 기존 F의 보관된 원자료가 있어야 한다.

**이미 생성한 스케줄을 다시 검증하고 분석할 때** 다음을 실행한다. 아래 명령은 원본 완주 기록을 읽어 검증 및 분석 파일을 재생성한다.

```sh
source experiment_g/env.sh
.venv/bin/python -B experiment_g/validate_g.py pilot --workers 2
.venv/bin/python -B experiment_g/validate_g.py G0 --workers 6
.venv/bin/python -B experiment_g/validate_g.py G1 --workers 6
.venv/bin/python -B experiment_g/analysis_g.py
.venv/bin/python -B experiment_g/cases_g.py
.venv/bin/python -B experiment_g/render_g.py
.venv/bin/python -B experiment_g/check_archive_g.py --workers 4
.venv/bin/python -B experiment_g/preserve_g.py after
```

**새 작업 사본에서 완주 기록까지 다시 생성할 때** 기존 F 파일들과 G 코드·계획서는 유지하고 G 결과가 비어 있는 사본에서 시작한다. 실험자가 사용하는 원본 작업 폴더의 결과는 그대로 둔다.

```sh
source experiment_g/env.sh
.venv/bin/python -B experiment_g/preserve_g.py before
.venv/bin/python -B experiment_g/build_g.py
.venv/bin/python -B experiment_g/grid_g.py
.venv/bin/python -B experiment_g/checks_g.py
.venv/bin/python -B experiment_g/run_g.py start pilot
.venv/bin/python -B experiment_g/validate_g.py pilot --workers 2
.venv/bin/python -B experiment_g/run_g.py start G0 --workers 6
.venv/bin/python -B experiment_g/validate_g.py G0 --workers 6
.venv/bin/python -B experiment_g/lock_g.py
.venv/bin/python -B experiment_g/run_g.py start G1 --workers 6
.venv/bin/python -B experiment_g/validate_g.py G1 --workers 6
```

이후 위의 `analysis_g.py`부터 차례대로 실행한다. `checks_g.py`에는 기존 `observer_checks.json`이 없을 때 별도 관측기 대조를 생성하는 단계가 있다. 단위·관측기 검사와 파일럿 실행은 본 집계에서 제외한다. 실행이 도중에 중단되면 동일한 동결 명세에서 `run_g.py resume G0` 또는 `run_g.py resume G1`으로 재개한다. 검증 오류는 첫 불일치를 확인한 뒤 별도 명세로 재검증한다.

[파일럿 검증](pilot/validation.json)은 기존 F와 기준 실행 14개를 대조한다. [G0 검증](G0/validation.json)은 2,008건 전체와 파일럿 14개를, [G1 검증](G1/validation.json)은 개입 전 상태와 대상 사건, 파일럿의 최초 사건 13개, [F2 및 E3t의 등가 대조](G1/equivalence.csv)를 확인한다. 파일럿에만 있는 QAOA step 21은 목표 step 이전의 결정 보존을 확인하기 위한 것이다. G2의 후속 대안 실행을 시작하거나 G3 회로를 생성하지 않는다.

### 실행 후 보조 코드

[G1 전 코드 해시](analysis_lock.json)를 확인한다. 동결된 독립 검산 코드에 경로 변수 `CODE`의 정의가 누락되어 첫 호출이 중단됐다. `check_archive_g.py`에서 동결 파일이 그대로인지 확인하고 `experiment_g` 경로를 전달해 전체 검산을 다시 수행했다. `render_g.py`는 표시 자릿수와 배치 비교 그림을 조정하고 [길이 차이별 사후 집계](descriptive_gap.csv)를 만든다. 0–2와 3 이상의 구분은 결과를 본 뒤 추가했으며 판단 규칙으로 쓰지 않았다. `lock_g.py`는 기존 G1 직전에 사용한 해시 저장 명령을 새 작업 사본에서 재현하기 위한 파일이다.
