# Harvest Defer Study

**경로 충돌이 끝내 남으면, 어떤 연산을 미뤄야 회로 전체가 더 빨리 끝날까?**

QUICK · 2026-2 · FTQC compilation · [v1.0.0-g2c](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c) · [진행 상태](RESEARCH_STATUS.md) · [변경 이력](CHANGELOG.md)

재배선 뒤에도 여러 연산이 같은 셀을 필요로 하면 Harvest는 연산을 하나씩 미룬다. 이 연구는 지금 혼잡을 많이 해소하는 선택과, 남은 의존 사슬이 긴 연산을 보호하는 선택이 각각 언제 유리한지 같은 초기 조건에서 비교한다.

**초기 실험부터 G2c까지 완료했다.** [G2d](conference/B/plans/G2d_large_loss_characteristics.md)는 큰 손실이 생기는 사건을 조사할 계획서 1안이다. 아직 새 손실 경계나 예측 결과는 없다.

## 필요한 자료부터 선택하기

| 목적 | 바로가기 |
| --- | --- |
| 연구를 처음 읽는다 | [연구 개요](01_feedback/research_overview.md) · [실험별 동기와 결과](01_feedback/experiment_summary.md) · [용어](03_research_notes/terminology.md) |
| 결과를 검토하고 의견을 남긴다 | [피드백 가이드](01_feedback/README.md) · [열린 질문](01_feedback/open_questions.md) · [검토 의견 작성](https://github.com/equivoque-jk/harvest-defer-study/issues/new?template=research-review.md) |
| AI에 검토를 요청한다 | **[피드백 ZIP 다운로드](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Harvest_Feedback_G2c.zip)** · [한국어 요청문](01_feedback/feedback_prompt_KO.md) · [English prompt](01_feedback/feedback_prompt_EN.md) |
| 표와 시각 자료를 확인한다 | [주요 그림](01_feedback/figures/README.md) · [핵심 결과 CSV](01_feedback/key_results/README.md) · [실험별 보고서](conference/B/reports/) |
| 다른 컴퓨터에서 이어서 작업한다 | **[실험 이관 가이드](02_transfer/README.md)** · [환경 설정](02_transfer/setup_guide.md) · [Codex 인계 프롬프트](02_transfer/codex_handoff.md) |
| 다음 실험을 설계한다 | [G2d 검토 의견](03_research_notes/future_work.md) · [실험 로드맵](03_research_notes/experiment_roadmap.md) · [계획서 전체](conference/B/plans/) |

비공개 저장소다. 첨부 파일을 받으려면 읽기 권한이 있는 계정으로 로그인한다. 폴더는 용도를 구분한다. 저장소 읽기 권한은 전체 코드와 Release에도 적용된다.

## 무엇을 확인했나

| 질문 | 관측 결과 |
| --- | --- |
| 마지막에 연산을 미룰 일이 얼마나 자주 생기나? | [실험 B 재집계](01_feedback/key_results/README.md)의 3포트·1 step 재공급(F1)에서 기존 정책은 전체 80,591 step 중 40.42%에서 한 개 이상, 2.50%에서 두 개를 미뤘다. |
| 긴 의존 사슬을 항상 먼저 보호해야 하나? | [D](conference/B/reports/B_experiment_D.md)의 32·40큐비트 F1에서 같은 세 기준의 순서만 바꾸면 두 회로 계열 모두 혼잡 우선의 평균 완료 시간이 더 짧았다. [E](conference/B/reports/B_experiment_E.md)에서는 후속 경합에 따라 유리한 선택이 달라졌다. |
| 실행 가능한 두 경로를 함께 살리면 도움이 되나? | [F](conference/B/reports/B_experiment_F.md)의 새 F1 160조건에서 반복 교정이 기존 Criticality 우선 정책보다 평균 5.875 logical step을 줄였다. |
| 다음 한 step을 살피면 언제 중심을 보호할지 알 수 있나? | [G2c](conference/B/reports/B_experiment_G2c.md)의 QAOA·F1 후속 기회 한 곳에서 보호 기준 0.25는 기존 예측 모형보다 0.0675 step 단축했다. 고정 BC 대비 단축량은 −0.0138, 95% 구간은 [−0.0828, +0.0474]였다. |

![G2c에서 D가 고른 임계값과 기존 평가 표본에서의 단축량](conference/B/results/followup/G2c/figures/threshold.png)

한 번의 선택을 바꾼 결과와 전체 정책을 적용한 결과는 별도로 해석한다. 시간은 PCB 연산 하나를 1 step·1 state로 두는 logical makespan이다. G2c의 F NEW는 이미 본 회로다. [해석 범위와 한계](01_feedback/limitations.md) · [선행 연구](03_research_notes/literature_review.md)

## 데이터 다운로드

일반 clone에는 코드, 계획서, 보고서와 핵심 표가 들어 있다. 전체 실험을 복원하려면 **같은 태그의 저장소에 아래 네 ZIP을 추가**한다. [Release 전체](https://github.com/equivoque-jk/harvest-defer-study/releases/tag/v1.0.0-g2c) · [SHA-256 목록](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/SHA256SUMS.txt)

| ZIP | 내용 | 다운로드 크기 |
| --- | --- | ---: |
| [01 · 초기 및 확장](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_01_Baseline.zip) | 기준 실행, 진단, 파일럿과 재현 | 552 MiB |
| [02 · A–C](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_02_ABC.zip) | 입력 전처리, 공급과 배치 | 1.29 GiB |
| [03 · D–F](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_03_DEF.zip) | 정책 분해, 합성 회로, 반복 교정 | 991 MiB |
| [04 · G0–G2c](https://github.com/equivoque-jk/harvest-defer-study/releases/download/v1.0.0-g2c/Data_04_G.zip) | 한 번의 선택, 다음 step 가상 배선, G2d 준비 자료 | 1.47 GiB |

### 전체 이관

GitHub CLI 로그인 후 Python 3.12로 실행한다. 모든 ZIP은 SHA-256을 대조한다. 기존에 다른 내용의 파일이 있으면 중단한다.

```sh
gh repo clone equivoque-jk/harvest-defer-study -- --branch v1.0.0-g2c
cd harvest-defer-study
python 02_transfer/download_data.py --all
python 02_transfer/verify_data.py --all
```

**G2d 준비만 필요하면** 두 명령의 `--all`을 `--experiment G2d`로 바꾼다. 전체 104,323개 중 25,037개로 G2c 독립 검산이 가능하다. [오프라인 복원](02_transfer/README.md) · [실험별 의존 관계](02_transfer/dependency_map.md) · [재현 및 검산 명령](02_transfer/reproduction_guide.md)

원자료의 상대경로는 `conference/B/`를 기준으로 유지했다. 원본 문서의 일부 대용량 증거 링크는 해당 ZIP을 복원한 후 로컬에서 열린다. [연구 기록](03_research_notes/README.md)과 [초기 질문](conference/B/B_CODEX_PLAN.md#L40)에서 실험의 범위를 확인할 수 있다.
