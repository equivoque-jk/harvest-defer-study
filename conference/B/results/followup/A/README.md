# 실험 A 재현과 결과 읽기

[개정 계획서](../../../plans/A_identity_removal_v2.md) · [실험 보고서](../../../reports/B_experiment_A.md) · [실행 상태](progress.json) · [검산](preservation_check.json)

## 1. 비교 대상

[기준 A0](../../expanded/main/)의 264개 QPY를 그대로 사용한다. `fix_clifford=False`로 PCB를 변환한 직후 수치 시간 파라미터가 정확히 0인 단일 Pauli 회전만 제거해 A1을 만든다. 두 정책, 두 배치 및 두 공급 모드는 양쪽 단계에서 같다. `U`는 unlimited, `F5`는 위쪽 포트 세 개가 충전된 상태에서 시작하는 cooldown 5 조건이다. 각 입력은 네 쌍으로 나타나고, 한 쌍은 두 정책 실행으로 구성된다.

- [전처리](preprocessing.csv)와 [대응표](operation_map.jsonl)에서 원본 ID, 잔존 ID 및 삭제 위치를 확인한다. [고정 PCB](pcb_operations.jsonl.gz)에는 A1의 연산·선행 관계가 순서대로 들어 있다.
- 회전 분류는 [계열별](rotation_by_family.csv), [회로별](rotation_inventory.csv), [원본 연산별](rotation_occurrences.csv.gz)로 제공한다. `global_phase_nonzero`는 기타 회전의 부분집합이다. 분류는 저장된 수치에만 적용한다.
- [실행별](runs.csv)로 A1의 `run_id`, `attempt`, `raw_sha256` 및 연결된 A0 ID와 해시를 기록한다. A1의 원자료 경로는 `runs/<run_id>/attempt-001/raw.json.gz` 형식이다. 재시도가 있으면 실제 attempt 번호를 사용한다. A0 원자료는 기준 폴더의 runs 아래에 있다.
- [전체 비교](summary.csv)와 [변경 조건](changed_pairs.csv)의 `a0_`, `a1_`은 각각 제거 전과 후다. `delta_steps`는 congestion에서 criticality를 뺀 값, `delta_pct`는 이를 congestion의 길이로 나눈 백분율이다. 양수이면 criticality가 짧다. `*_saving`은 정책별 A0−A1, `gap_change`는 D1−D0, `rate_change_pp`는 R1−R0다.
- [그룹 통계](grouped.csv)는 `subset`과 `group_by`를 지정하여 읽는다. `all`, `changed`, `unchanged`와 여러 집계 수준에는 같은 관측이 포함된다. 이들을 서로 더하지 않는다. [개별 회로](by_instance.csv)는 네 조건을 묶었다. [전이표](transition.csv)는 부분집합별로 원본 3개 분류 × 제거 후 3개 분류를 모두 제공한다.
- [최초 차이](splits.csv)의 시각은 0부터 시작한다. `t_drop`은 최초로 다른 대상을 미룬 step, `t_exec`은 완료 집합 차이, `t_resource`는 완료 ID별 자원 대응의 차이, `t_resource_same`은 완료 집합이 같은 상태에서 자원만 달라진 시각이다. 해당 사건이 없으면 빈칸이다. 같은 step의 선택 순서만 바뀐 경우는 `only_drop_order_at_split`으로 표시한다.
- [변경 조건의 선택·완료 기록](changed_trace.csv)에서 ID는 원본 기준이다. `zero_defers`는 반복 선택을 포함하며, `zero_only_steps`와 `mixed_steps`는 각각 0만 실행한 step과 비영 회전이 함께 실행된 step이다. 최다 defer 횟수가 동률이면 단계 안에서 ID가 작은 연산을 택한다. [요약](changed_trace_groups.csv)과 [F5 전제 검사](f5_bounds.csv)도 함께 둔다.
- [VQE-SU2](cases/vqe_su2-12-compact-unlimited/)와 [QNN](cases/qnn-12-compact-unlimited/)의 `timeline.csv`는 실제 완료 순서, `occurrences.csv`는 같은 원본 연산의 전후 비교, `first_split.json`은 최초 공통 후보와 후속 완료 시각을 담고 있다.

## 2. 실행 환경

아래 명령은 프로젝트의 `conference/B`에서 실행한다. 기존 가상 환경과 [의존성 잠금 파일](../../../requirements.lock)을 사용한다. [A0의 기준 명세](../../expanded/main/manifest.json)와 [A1 명세](manifest.json)에 기록된 코드 및 환경 지문이 일치해야 한다. 원본 QPY와 A0 결과는 읽기 전용 기준으로 사용한다.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH=harvest/src:study
export MPLCONFIGDIR=.mplconfig XDG_CACHE_HOME=.cache
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m pytest -p no:cacheprovider -q study/test_identity.py study/test_identity_inventory.py study/test_identity_analysis.py study/test_policy.py study/test_expanded.py study/test_analysis.py harvest/src/tests/test_harvest_scheduler.py harvest/src/tests/test_magic_state_factory.py
```

## 3. 재실행 또는 재개

새로 재현할 때는 비어 있는 별도 경로를 선택한다. 이름과 생성 시각이 바뀌므로 새 manifest ID와 run ID가 생성된다. 원본 보존 목록에는 새 실행 당시의 파일이 반영된다. 이미 고정한 manifest 아래에서는 `scan`과 `freeze`를 반복하지 않는다.

```sh
export HARVEST_A_OUTPUT=results/followup/replay_A
.venv/bin/python study/identity_batch.py scan
.venv/bin/python study/identity_batch.py freeze pilot --workers 1 --timeout 480 --budget 1800
.venv/bin/python study/identity_batch.py execute pilot
.venv/bin/python study/identity_check.py
.venv/bin/python study/identity_batch.py freeze main --workers 6 --timeout 480 --budget 14400
.venv/bin/python study/identity_batch.py execute main
```

중단 시 같은 출력 경로와 환경에서 해당 단계의 `execute`만 다시 사용한다. 완료된 체크포인트의 해시와 manifest를 검사한다. 실패·timeout 원인을 검토한 후에만 `--retry-failed`를 사용한다. 유효성 검사 실패가 발생하면 해당 실행을 보존하고 원인을 확인한다. macOS에서는 긴 실행에 `/usr/bin/caffeinate -i`를 앞에 붙여 시스템 유휴 잠자기를 방지했다.

## 4. 분석만 재생성하기

동일한 환경에서 아래 순서로 분석한다. 기본 경로는 이 문서가 있는 `results/followup/A`다. 별도 재현본은 앞서 지정한 `HARVEST_A_OUTPUT`을 유지한다. 아래 단계는 해당 경로의 파생 표·그림을 다시 쓴다. 실행 원자료와 원래의 1,056쌍은 수정하지 않는다.

```sh
.venv/bin/python study/identity_inventory.py
.venv/bin/python study/identity_analysis.py
.venv/bin/python study/identity_tables.py
.venv/bin/python study/identity_detail.py
.venv/bin/python study/plot_identity.py
.venv/bin/python study/identity_audit.py
```

본 실행 도중 분석을 시작할 때는 `identity_analysis.py --follow`를 사용한다. 두 정책의 결과가 모두 기록된 쌍부터 대조하고 전체 배치가 끝난 뒤 표를 확정한다. 중간 상태는 [분석 진행 기록](analysis_progress.json)에서 확인한다. [실패 목록](failures.csv)이 비어 있지 않으면 전체 완료를 전제한 최종 검산은 통과하지 않는다. 완료되지 않은 쌍은 성능 통계에서 제외하고 원인을 따로 보고한다.

`identity_batch.py`는 별도 프로세스에서만 A1의 전처리 함수를 연결한다. 모든 실행에서 실제 DAG와 명세의 DAG 해시를 대조한다. 기존 Harvest·runner와 원본 계획서를 포함한 보호 목록은 [여기](preserved_sha256.json)에 있다. 이전 단계에서 보존한 결과는 새 관측 수에 더하지 않는다.
