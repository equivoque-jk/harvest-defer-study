# 결과 검산과 실험 재개

## 보관본으로 확인할 수 있는 것

[복원 명령](README.md)으로 이관본과 원자료를 확인한다. `--git-only`는 처음부터 Git에 포함한 실험 자료, `--experiment G2d`는 Git과 04, `--all`은 전체 실험 자료를 확인한다. 아래 모든 명령은 저장소 루트에서 시작한다.

### G2c · 원래 정책 선택과 단축량

[환경 설정](setup_guide.md)에 따라 저장소 루트의 `.venv`에 NumPy를 설치한 뒤 실행한다. 아래 예시는 macOS·Linux용이다. Windows용 명령도 환경 설정 문서에 있다. 이 검산기는 기존 출력 파일에 쓰지 않는다.

```sh
.venv/bin/python 02_transfer/verify_data.py --experiment G2d
cd conference/B
. ./experiment_g2c/env.sh
../../.venv/bin/python -B experiment_g2c/audit.py
```

[검산 결과](../conference/B/results/followup/G2c/audit.json)와 비교한다. 기대값은 `passed=true`, `matched_event_keys=3735`, `actions_verified=22410`, `action_mismatches=0`, `tau="0.25"`이다. 기존 MSNR 대비 개선과 고정 BC 대비 단축은 각각 +0.06752, −0.01382 step이다. 각 출력의 실수 끝자리는 환경에 따라 다를 수 있다.

### B · 순차적으로 두 연산 이상 미룬 step

```sh
python 02_transfer/download_data.py --experiment B
python 01_feedback/key_results/defer_frequency.py > frequency_check.csv
```

[보관 집계](../01_feedback/key_results/defer_frequency.csv)에서 `scope=all`, `supply=F1`, `policy=congestion`을 찾는다. 80,591 step, 32,577번의 1회 이상, 2,011번의 2회 이상이 기준값이다. 이 집계는 B의 원래 정책 실행을 재사용한다.

## 새 실험을 시작하기 전

1. 복원본은 검산용으로 보존한다. 다른 경로에 새 작업 사본을 만든다. Git으로 복제했다면 `git switch -c research/g2d`로 새 분기를 만든다. ZIP에서 시작했다면 별도 폴더에서 작업한다.
2. 원본 경로를 그대로 사용하는 실행기가 있다. [단계별 의존 관계](dependency_map.md)에서 해당 README를 읽고 신규 산출물을 둘 경로를 먼저 결정한다. 기존 출력 파일을 수정하는 명령과 읽기 전용 검산 명령을 구분한다.
3. 기존 실행기는 실행 당시의 환경·소스·커밋 지문을 대조할 수 있다. 환경 차이로 갱신이 필요하면 기준 명세는 보존하고 새 명세를 만든다. 기존 `audit.json`을 다시 기록하는 스크립트는 보관본에서 실행하지 않는다.
4. G2d는 [1안](../conference/B/plans/G2d_large_loss_characteristics.md)과 [검토 의견](../03_research_notes/future_work.md)까지만 있다. 새 손실 기준 확정이나 학습은 후속 과제다. `--experiment G2d`는 해당 분석용 입력을 복원하는 옵션이다.

## 배포 준비 과정에서 확인한 범위

기준 Mac에서 Git 스냅샷으로 만든 별도 디렉터리에 네 개의 로컬 ZIP을 복원했다. 104,323개 실험 파일의 크기와 SHA-256을 재검증했다. G2c 독립 검산과 B step별 빈도 집계를 재실행했다. 별도 사본에서 Git 이력과 수정된 Harvest 파일 4개를 대조했다. 기존 전체 스케줄러 재실행과 타 운영체제 시험은 이번 이관 검증 범위에 포함하지 않았다.
