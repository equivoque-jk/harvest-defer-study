# B 연구 재현

`conference/B`에서 실행한다. `requirements.lock`은 관측한 Python 3.12.13 환경의 패키지 버전이다. 이 폴더의 기존 가상환경을 사용할 때는 아래 `export`만 실행하면 된다.

```sh
UV_CACHE_DIR=/private/tmp/ftqc-b-uv uv venv --python /opt/homebrew/bin/python3.12 .venv
UV_CACHE_DIR=/private/tmp/ftqc-b-uv uv pip sync --python .venv/bin/python requirements.lock
export PYTHONHASHSEED=0 PYTHONPATH=harvest/src MPLCONFIGDIR=.mplconfig XDG_CACHE_HOME=.cache
```

## 같은 manifest로 새로 실행하기

재실행에서는 `results/replay`를 사용했다. 다음 예시는 새 결과를 `results/replay_02`에 기록한다. 이미 존재하는 결과 폴더로 `batch.py execute`를 호출하면 기존 완료 기록을 재사용하므로, 새 실험을 할 때마다 빈 폴더로 시작한다. 중단 후 재개할 때는 해당 배치의 `execute` 명령부터 같은 폴더로 이어간다.

```sh
replay_dir=results/replay_02
mkdir "$replay_dir"
mkdir "$replay_dir/baseline"
cp -R inputs "$replay_dir/inputs"
baseline_tree=$(mktemp -d /private/tmp/harvest-b-baseline.XXXXXX)
git -C harvest archive 05b260e08f0199a8159219f9678ebd8fb0d55a39 | tar -xf - -C "$baseline_tree"
PYTHONPATH="$baseline_tree/src" .venv/bin/python study/baseline.py --original --output "$replay_dir/baseline/original.json"
.venv/bin/python study/baseline.py --output "$replay_dir/baseline/congestion.json"
cmp results/baseline/original.json "$replay_dir/baseline/original.json"
cmp "$replay_dir/baseline/original.json" "$replay_dir/baseline/congestion.json"
.venv/bin/python -m pytest -q study/test_policy.py study/test_analysis.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
(
  cd "$replay_dir" || exit 1
  export PYTHONPATH=../../harvest/src MPLCONFIGDIR=../../.mplconfig XDG_CACHE_HOME=../../.cache
  ../../.venv/bin/python ../../study/make_inputs.py diagnostics
  ../../.venv/bin/python ../../study/diagnostic_tradeoff.py
)
.venv/bin/python study/batch.py execute results/pilot_manifest.json "$replay_dir/pilot"
.venv/bin/python study/analyze.py "$replay_dir/pilot"
cmp results/pilot/summary.csv "$replay_dir/pilot/summary.csv"
cmp results/pilot/decisions.jsonl "$replay_dir/pilot/decisions.jsonl"
.venv/bin/python study/batch.py execute manifest.json "$replay_dir/main"
.venv/bin/python study/analyze.py "$replay_dir/main" --figures "$replay_dir/figures" --diagnostics "$replay_dir/results/diagnostic_design"
.venv/bin/python study/verify_replay.py "$replay_dir"
```

`verify_replay.py`는 기준 기록과 재실행의 시각을 대조한 뒤 측정 시간·메모리·시도 번호를 제외한 결과를 비교한다. 입력의 wire 순서로 의존성과 bottom-level을 복원하고, step별 admission·포트 공급·routing cell 용량과 매 drop의 key를 다시 계산한다. 검증 대상은 이 연구에서 사용한 Pauli rotation 회로다. 결과 파일은 재실행 폴더의 `comparison.json`이다.

## 첫 실행과 manifest 생성 기록

깨끗한 기준 checkout에서 최초로 실행한 명령은 다음과 같다. 이미 패치를 적용한 checkout에서는 위의 임시 폴더 방식을 쓴다.

```sh
.venv/bin/python study/baseline.py --original --output results/baseline/original.json
```

기능을 추가한 뒤 기준 커밋 소스를 별도 임시 폴더에 풀어 원본과 신규 congestion 모드를 대조한다.

```sh
baseline_tree=$(mktemp -d /private/tmp/harvest-b-baseline.XXXXXX)
git -C harvest archive 05b260e08f0199a8159219f9678ebd8fb0d55a39 | tar -xf - -C "$baseline_tree"
PYTHONPATH="$baseline_tree/src" .venv/bin/python study/baseline.py --original --output "$baseline_tree/original.json"
.venv/bin/python study/baseline.py --output "$baseline_tree/congestion.json"
cmp results/baseline/original.json "$baseline_tree/original.json"
cmp "$baseline_tree/original.json" "$baseline_tree/congestion.json"
.venv/bin/python -m pytest -q study/test_policy.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
```

E1 설계 검증 및 E2 pilot의 실제 명령은 다음과 같다. `--cases`와 `freeze`는 수집 파일을 새로 만들 때 사용한다. 보존된 manifest로 재현할 때는 `execute`부터 실행한다.

```sh
.venv/bin/python study/make_inputs.py diagnostics
.venv/bin/python study/make_inputs.py pilot --cases results/pilot_cases.json
.venv/bin/python study/batch.py freeze E2 results/pilot_cases.json results/pilot_manifest.json --timeout 45 --budget 1800
.venv/bin/python study/batch.py execute results/pilot_manifest.json results/pilot
.venv/bin/python study/analyze.py results/pilot
```

본 실험은 하나의 worker가 정책별 독립 프로세스를 실행한다. 진단과 timing은 별도 실행이며, timing에서는 정책 순서를 조건과 반복에 따라 교차한다. QPY·코드·환경 해시를 확인하고 각 실행의 완료 여부를 `progress.json`에 기록한다. 기존 폴더로 같은 명령을 다시 실행하면 기록된 실행을 건너뛴다. `--retry-failed`를 붙이면 실패한 실행만 새 시도로 기록하고 이전 시도를 보존한다.

```sh
.venv/bin/python study/make_inputs.py main --cases results/main_cases.json
.venv/bin/python study/batch.py freeze E3 results/main_cases.json manifest.json --timeout 20 --budget 28800 --timing 3
.venv/bin/python study/batch.py execute manifest.json results/main
.venv/bin/python study/analyze.py results/main --figures reports/figures
```

배치가 끝난 뒤 보고서에 들어가는 수치표를 raw 집계로부터 다시 생성한다.

```sh
.venv/bin/python study/report_tables.py results/main reports/B_results.md
```

다른 checkout에 구현을 재현하려면 같은 기준 커밋을 checkout한 뒤 패치를 적용한다. 연구용 스크립트와 입력은 이 B 디렉터리의 파일을 사용한다.

```sh
git -C harvest apply --check "$PWD/harvest-defer.patch"
git -C harvest apply "$PWD/harvest-defer.patch"
```

위 두 줄은 정책을 적용하기 전의 새 checkout에서 사용한다. 현재 `harvest/`에는 패치가 적용되어 있다. 기준 커밋을 임시 폴더에 펼쳐 패치 적용 후 현재의 `src/harvest`와 소스 파일이 일치하는지 대조했다.

추가 작은 회로의 동시 실행 감소 사례는 아래 명령으로 찾고, 양쪽 trace를 `results/diagnostic_tradeoff/`에 저장했다.

```sh
.venv/bin/python study/diagnostic_tradeoff.py
```

재개는 완료된 본 배치에 `execute`를 다시 실행해 기존 결과 128개를 재사용하는 것으로 검증했다. Timeout 점검은 본 실험과 별도 manifest에 같은 pair를 넣어 1초 제한으로 실행했다. 두 timeout의 makespan이 null로 남고, 기본 재실행은 기록을 재사용했다. `--retry-failed` 실행 후 각 run에 두 번의 timeout 시도가 보존됐다.

```sh
.venv/bin/python study/batch.py freeze runner-check results/runner_check_cases.json results/runner_check_manifest.json --timeout 1 --budget 20
.venv/bin/python study/batch.py execute results/runner_check_manifest.json results/runner_check
.venv/bin/python study/batch.py execute results/runner_check_manifest.json results/runner_check
.venv/bin/python study/batch.py execute results/runner_check_manifest.json results/runner_check --retry-failed
```

재실행에서는 별도 폴더에서 1초 제한을 다시 적용하고 실패 표까지 검증했다. 두 정책의 timeout이 기록됐고 유효한 비교 쌍은 0개였다.

```sh
.venv/bin/python study/batch.py execute results/runner_check_manifest.json results/replay/timeout_fresh
.venv/bin/python study/analyze.py results/replay/timeout_fresh
```

## 확장 실험 재현

`conference/B`에서 기존 가상환경과 저장된 QPY를 쓴다. 원본 16쌍의 runner와 manifest는 그대로 재생할 수 있다. 확장 runner는 기존 `experiment.run`과 `verify_replay.verify_trace`를 호출해 정책별로 새 DAG·layout·factory·scheduler를 구성한다.

```sh
export PYTHONHASHSEED=0 PYTHONPATH=harvest/src MPLCONFIGDIR=.mplconfig XDG_CACHE_HOME=.cache
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m pytest -q study/test_policy.py study/test_analysis.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
.venv/bin/python -m pytest -q study/test_expanded.py
```

처음 확장 입력과 manifest를 만들 때 아래 명령을 사용했다. 생성기는 이미 존재하는 manifest를 덮어쓰지 않는다. Pilot은 worker 한 개에서 16쌍을 실행하고 입력·설정과 압축 trace를 `results/expanded/pilot/`에 남긴다.

```sh
/usr/bin/caffeinate -i .venv/bin/python study/expanded_inputs.py
/usr/bin/caffeinate -i .venv/bin/python study/expanded_batch.py freeze results/expanded/main/manifest.json --widths 12 16 20 24 32 40 --seeds 20 --workers 6 --timeout 480 --budget 28800
```

고정 manifest에서 실행하거나 재개하는 명령은 다음과 같다. `progress.json`의 `recorded`, `statuses`, `state`로 진행 상황을 확인한다. `--retry-failed`는 실패한 실행을 새 시도로 기록한다. `invalid`가 발생하면 원인을 검토한 후 수정한 코드에 대해 별도 manifest가 필요하다.

```sh
/usr/bin/caffeinate -i .venv/bin/python study/expanded_batch.py execute results/expanded/main/manifest.json
```

새 결과 디렉터리에서 같은 실험을 처음부터 다시 수행하려면 새 디렉터리에 기존 manifest만 복사한다. manifest가 가리키는 원본 QPY를 그대로 사용하고 새 디렉터리 안에 checkpoint와 원자료를 쓴다. 아래 예시는 `results/expanded/repeat`가 아직 없는 경우의 재실행 절차다.

```sh
mkdir results/expanded/repeat
cp results/expanded/main/manifest.json results/expanded/repeat/manifest.json
/usr/bin/caffeinate -i .venv/bin/python study/expanded_batch.py execute results/expanded/repeat/manifest.json
```

확장 실행의 `runs/<run_id>/attempt-001/record.json`에는 측정치와 raw 파일의 SHA-256이 있다. `raw.json.gz`에는 schedule, admission, packing, decisions와 양쪽 key가 들어 있다. 동일 worker가 여러 실행을 처리하므로 `peak_rss_bytes`는 그 시점까지의 프로세스 최대 RSS다. `compiler_seconds`는 진단 계측을 포함한다. 정책별 compiler 오버헤드를 별도로 추정한 표는 기존 16쌍의 timing 실행에 한정된다.

### 확장 원자료 검산과 집계 재생성

아래 명령으로 원자료 해시, 정책별 완료 상태와 첫 공통 상태를 대조하고 표와 그림을 생성한다. `--follow`는 새 배치에서 각 쌍이 끝나는 순서대로 분석을 시작할 수 있게 해 준다. 완료된 배치에서는 같은 명령으로 집계를 다시 만든다. `--pilot`은 보존한 확장 pilot의 결과표도 재생성한다.

```sh
/usr/bin/caffeinate -i .venv/bin/python study/analyze_expanded.py results/expanded/main --follow --pilot
.venv/bin/python study/expanded_tables.py results/expanded/main reports/B_expanded.md
.venv/bin/python study/plot_expanded.py results/expanded/main reports/expanded_figures
.venv/bin/python -m pytest -q study/test_expanded.py study/test_analysis.py study/test_policy.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
```

`results/expanded/preserved_sha256.json`은 확장 전에 기록한 기존 입력·결과·패치와 도표의 지문이다. 기존 16쌍에서 보존한 1,355개 파일을 집계 시점에 다시 대조했다. `results/expanded/main/checks.json`은 이 대조와 확장 run 검증 결과를 담고 있다.
