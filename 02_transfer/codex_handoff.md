# 새 Codex 세션에 전달할 요청문

저장소를 연 다음 아래 단락을 복사한다. 읽기와 복원·검산까지 요청하는 용도다. 실제 실험 진행 여부는 다음 단계에서 정한다.

---

Harvest 최종 defer 정책에 관한 연구를 이어서 검토하려고 해. 루트의 README.md, AGENTS.md, RESEARCH_STATUS.md부터 읽고 01_feedback/experiment_summary.md, 03_research_notes/discussion_notes.md를 참고해. 초기 질문은 conference/B/B_CODEX_PLAN.md, 단계별 실제 결과는 conference/B/reports/에 있어.

이관본은 v1.0.1-g2c, 원자료 네 ZIP은 v1.0.0-g2c야. 02_transfer/inventory.tsv.gz가 있는 이관본인지 확인하고, Python 환경과 디스크 여유를 점검해. ZIP으로 받은 경우 Git 메타데이터가 없어도 검산할 수 있어. 02_transfer/README.md에 따라 먼저 저장소 자료를 검증하고, G2c 검산에 필요한 04 묶음만 없으면 다운로드해서 복원해. 이미 내려받은 ZIP이 있으면 그걸 활용해. 기존 파일의 해시가 다르면 덮어쓰지 말고 경로와 영향 범위를 알려 줘. 02_transfer/reproduction_guide.md에 나온 G2c 독립 검산을 실행해서 행동 수와 주 지표를 보고해.

다음으로 conference/B/plans/G2d_large_loss_characteristics.md와 03_research_notes/future_work.md를 함께 읽어 줘. 큰 보호 손실과 미보호 손실의 정의, 5분할 중 분할 0의 회로 수, 희소 사건과 비교 가능한 조건의 분모, 상위 위험 순위와 정답 분리를 검토해. 기존 CL과 KCL 전체 정책의 차이, F의 반복 교정, G의 한 번 개입을 구분해서 이번 질문이 최초 연구 목표에 어디까지 답하는지도 평가해 줘.

완료된 범위와 직접 확인한 사실, 남은 검증, G2d 2안에 반영할 제안을 요약해 줘. 이번 요청에서는 계획서 수정과 신규 데이터 분석, 코드 변경, 외부 업로드는 진행하지 마.
