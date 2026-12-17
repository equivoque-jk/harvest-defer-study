# 다른 컴퓨터에서 이어서 작업하기

**[연구 동기와 전체 실험 흐름](../README.md)** · [이관 자료 v1.0.1-g2c](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.1-g2c) · [원자료 v1.0.0-g2c](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c) · [실험 상태](../RESEARCH_STATUS.md) · [인계 프롬프트](codex_handoff.md)

처음에는 [이관용 ZIP](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/Harvest_Transfer_G2c.zip)을 풀거나 아래 명령으로 저장소를 복제한다. 루트에 `README.md`가 있고 `02_transfer/inventory.tsv.gz`가 있는지 확인한다. 피드백 ZIP은 검토용 발췌본이라 복원 목록이 없다.

개정한 README와 이관 안내는 **v1.0.1-g2c**, 실행 기록을 담은 네 ZIP은 **v1.0.0-g2c**에 있다. 도구의 `v1.0.0-g2c` 출력은 원자료 버전이다. 이전에 받은 데이터 ZIP과 이미 복원한 실험 파일을 그대로 쓸 수 있다.

## 1. 필요한 범위 선택

| 하려는 일 | 준비할 자료 |
| --- | --- |
| 연구 설계와 결론 피드백 | [피드백 가이드](../01_feedback/README.md) 또는 [피드백 ZIP](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/Harvest_Feedback_G2c.zip) |
| G2c 독립 검산 또는 G2d 준비 | 이관용 ZIP(또는 태그의 저장소) + `Data_04_G.zip` |
| 앞선 실험까지 전체 이관 | 이관용 ZIP(또는 태그의 저장소) + Data 01–04 네 개 |
| 기존 실행기까지 재구성 | 별도 작업 사본, [환경 설정](setup_guide.md), [재현 안내](reproduction_guide.md) |

## 2. GitHub CLI로 가져오기

Python 3.12, Git, GitHub CLI를 사용한다. 권한이 있는 계정에서 `gh auth status`로 로그인 상태를 확인하고 필요하면 `gh auth login`으로 로그인한다. 기존 연구 원본과 분리된 새 경로에서 시작한다.

```sh
gh repo clone equivoque-jk/harvest-defer-study -- --branch v1.0.1-g2c
cd harvest-defer-study
python 02_transfer/verify_data.py --git-only
python 02_transfer/download_data.py --experiment G2d
python 02_transfer/verify_data.py --experiment G2d
```

전체를 원하면 마지막 두 명령에서 `--experiment G2d`를 `--all`로 교체한다. 먼저 G2d만 복원했다가 나중에 전체로 전환해도 된다. 검증 스크립트는 표준 라이브러리만 사용한다. 운영체제에 따라 `python`을 `python3.12` 또는 `py -3.12`로 바꾼다.

## 3. ZIP을 이미 받았거나 오프라인이라면

[이관용 ZIP](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/Harvest_Transfer_G2c.zip)과 [필요한 데이터 ZIP](dataset_index.md)을 받는다. 이관용 ZIP만 풀고, 데이터 ZIP은 파일명을 바꾸지 않고 `downloads` 폴더에 둔다. 아래 예시에서 `downloads`와 압축을 푼 `harvest-defer-study`는 같은 상위 폴더에 있다. `harvest-defer-study` 안에서 실행한다. 이 방법은 Python 3.12 표준 라이브러리만 사용하며 GitHub 로그인이 필요 없다.

[SHA-256 목록](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.1-g2c/SHA256SUMS.txt)에서 피드백용과 이관용 ZIP의 해시를 확인할 수 있다. GitHub가 자동 생성한 [Source code ZIP](https://github.com/equivoque-jk/harvest-defer-study/archive/refs/tags/v1.0.1-g2c.zip)도 같은 태그의 파일을 제공하지만 압축 파일 자체의 해시는 다를 수 있다.

```sh
python 02_transfer/download_data.py --all --from-dir ../downloads
python 02_transfer/verify_data.py --all --from-dir ../downloads
```

G2c 검산이나 G2d 준비에는 `Data_04_G.zip`만 두고 두 명령의 `--all`을 `--experiment G2d`로 바꾼다.

이미 있는 파일은 해시가 맞으면 유지하며 다르면 중단한다. 실행이 중단되면 문제 경로를 우선 별도로 보존하고 정상 사본에서 다시 실행한다. 다운로드·복원 중에는 ZIP 한 개 크기의 추가 임시 공간과 하드 링크를 지원하는 로컬 디스크가 필요하다. 전체 이관에는 10 GiB 이상 여유 공간을 권한다. 데이터 폴더에 쓰기 권한이 없거나 외장 디스크가 하드 링크를 지원하지 않으면 APFS·NTFS·ext4 같은 로컬 파일시스템으로 옮긴다.

## 4. 정상 여부 확인

- 저장소만 검증하면 역사적 실험 파일 3,851개, G 묶음까지 25,037개, 전체는 **104,323개**다. 인계 문서 등 새 배포 자료는 이 수에서 제외한다.
- 검증은 [상대경로·해시 목록](inventory.tsv.gz)을 기준으로 한다. `--from-dir`를 검증 명령에 더하면 원본 ZIP의 SHA-256도 대조한다.
- 파일이 정상이라면 [보관된 결과 검산](reproduction_guide.md)을 수행한다. 새 실험은 새 분기와 새 출력 경로를 사용한다. [데이터 범위](dataset_index.md)와 [선행 관계](dependency_map.md)도 참고한다.
