# 환경 설정

## 단계별 요구 사항

| 작업 | 환경 |
| --- | --- |
| 문서 검토 | 브라우저 또는 Markdown 뷰어 |
| ZIP 복원·SHA-256 확인 | Python 3.12 표준 라이브러리. 온라인 다운로드에는 권한이 있는 GitHub CLI |
| G2c 독립 검산 | Python 3.12와 NumPy 2.5.5, G 묶음 |
| 처음부터 스케줄링 | 별도 작업 사본, 이전 단계의 의존 자료 및 [패키지 버전](../conference/B/requirements.lock), 일부 단계는 Git 이력 필요 |

기준 환경은 macOS의 Python 3.12.13이다. 가상환경은 기기별로 만들고 저장소에는 넣지 않는다. Windows에서는 경로를 짧게 정한다. 예를 들어 `C:\work\harvest`를 쓸 수 있다. Windows에서 기존 셸 실행기를 사용할 때는 WSL의 Linux 파일시스템에서 작업하는 방식을 권한다. macOS 외 환경에서의 전체 스케줄링 재현은 검증하지 않았다.

## 빠른 검산 환경

데이터 복원 후 저장소 루트에서 실행한다. 아래 예시는 macOS·Linux용이다.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install numpy==2.5.5
cd conference/B
. ./experiment_g2c/env.sh
../../.venv/bin/python -B experiment_g2c/audit.py
```

PowerShell에서도 저장소 루트에서 시작한다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install numpy==2.5.5
Set-Location conference/B
$env:PYTHONHASHSEED = "0"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:VECLIB_MAXIMUM_THREADS = "1"
..\..\.venv\Scripts\python.exe -B experiment_g2c/audit.py
```

## 전체 재실행 준비

새 작업 사본의 루트에서 기존 실행 문서와 같은 위치에 가상환경을 만든다. 이전 명세가 검사하는 OS, CPU 및 패키지 지문을 새 환경과 임의로 같게 바꾸지 않는다.

```sh
cd conference/B
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip check
```

[초기 실행 안내](../conference/B/RUNBOOK.md), [A–C](../conference/B/RUNBOOK_v2.md), [후속 실험](reproduction_guide.md)에서 각 단계의 실행 위치와 환경변수를 확인한다. Python 3.12에서도 플랫폼에 따라 같은 버전의 바이너리가 없을 수 있다. 환경을 바꾸면 별도의 명세로 관리한다. 일부 그림 생성 코드는 Apple SD Gothic Neo의 macOS 경로를 사용한다. 보존된 PNG 열람과 수치 검산에는 해당 글꼴이 필요 없다.

## Harvest 기준 이력

[기준 소스](https://github.com/jannikpflieger/harvest_magic_state/tree/05b260e08f0199a8159219f9678ebd8fb0d55a39)와 [수정 패치](../conference/B/harvest-defer.patch)를 기록했다. 저장소의 `conference/B/harvest/`에는 수정된 파일이 들어 있어 패치를 또 적용할 필요가 없다. 의존하는 코드의 출처와 권리는 원 프로젝트를 따른다.

이전 실행기의 일부는 `git -C harvest rev-parse HEAD`로 하위 저장소의 커밋을 직접 확인한다. 일반 복원과 G2c 검산에는 이 단계가 필요 없다. 해당 실행기를 재현할 때만 **기록 보관본과 분리된 작업 사본**에서 아래 명령을 쓴다. 경로가 이관 저장소 루트인지 먼저 확인한다.

```sh
python 02_transfer/restore_harvest_git.py
git -C conference/B/harvest rev-parse HEAD
git -C conference/B/harvest status --short
```

도구는 [원본 커밋 묶음](harvest-upstream.bundle)을 임시로 풀고 패치 결과와 소스의 바이트 일치를 확인한다. 그 후 기존 파일을 덮어쓰지 않고 하위 Git 메타데이터만 설정한다. 다른 PC의 인증 정보나 원격 설정은 옮기지 않는다. HEAD는 `05b260e08f0199a8159219f9678ebd8fb0d55a39`이고, 기존 파일 3개 수정과 `criticality.py` 추가가 표시되는 것이 정상이다. 내부 저장소에 대한 초기화·강제 체크아웃은 이 변경을 손상시킬 수 있다.
