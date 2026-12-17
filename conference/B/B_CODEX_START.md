# 로컬 Codex 시작 안내

기본 선택: **GPT-6.2 Sol / Medium**, 일반 실행 모드.  
핵심 정책 구현 단계에는 Sol High, 구현·연구적 검토에는 Astra High를 권장한다.  
세부 배분과 상향 조건은 B_CODEX_PLAN.md의 9절에 있다.

## 준비

이 파일과 B_CODEX_PLAN.md를 다음 프로젝트 폴더에 두고 로컬 Codex에서 해당 폴더를 연다.

~~~text
/Users/gwaec/Desktop/고려대학교/QUICK/2026/26-2/FTQC_Compilation_Project/conference/B
~~~

CLI를 사용한다면 모델은 다음처럼 선택할 수 있다. 작업 디렉터리는 위 폴더로 설정한다.

~~~bash
codex --model gpt-6.2-sol
~~~

## 처음 전달할 프롬프트

아래 내용을 그대로 전달한다.

~~~text
B_CODEX_PLAN.md를 이 작업의 실행 명세로 사용해.

목표는 동일한 Harvest operation DAG, layout, mapping, 공급 모형에서
기존 congestion 기반 defer와 criticality 우선 defer의 효과를 비교·분석하는 것이다.
계획서에 적힌 두 정책과 범위를 유지해. 새 연구 정책이나 rollout을 추가하지 마.

P0부터 시작해 로컬 저장소 상태, 상위/현재 AGENTS.md, 실제 Harvest 호출 경로를 확인하고
작은 baseline을 재현해. 공개 참조 commit과 이 checkout이 다르면 차이를 기록해.
기존 사용자 변경은 보존해.

이후 P1–P4의 구현, 핵심 검증, 진단 예제, pilot을 진행해.
변경은 post-PCB DAG의 bottom-level 계산, operation-ID 전달,
final-drop 대상 선택, 실험 기록·runner에 한정해.
새 key의 첫 항이 음수이므로 기존 best_score 초기값과 종료 조건을 그대로 쓰지 마.

단계별 결과를 짧은 STAGE_STATUS.md에 기록하고 실제 검증한 명령을 RUNBOOK.md에 남겨.
통상적인 세부 설정은 계획서 기본값과 pilot 실측으로 정하고 계속 진행해.
실제 범위 변경이나 해결 불가능한 차단 사항이 있을 때만 질문해.

야간 실험은 모델을 반복 호출하는 구조가 아니라,
timeout·checkpoint·resume이 있는 로컬 스크립트로 실행하게 만들어.
각 run마다 전체 로그를 읽거나 에이전트를 다시 띄우지 마.
본 실험 전 manifest를 고정하고, 개선·악화·무차이·실패를 모두 보존해.

사용량을 아끼기 위해 필요한 파일과 실패 부분만 읽고 요약해.
모델을 바꿀 수 없는 경우 바꿨다고 주장하지 말고, 현재 작업과 검토 필요 지점을 남겨.
~~~

## Astra 검토를 요청할 때 전달할 범위

전체 연구 대화를 다시 붙이지 않는다. 다음 네 항목이면 충분하다.

1. 검토할 계획서 절과 현재 commit.
2. 핵심 구현 diff 또는 분석 코드.
3. E0 검증 결과 또는 선택한 작은 사례의 trace.
4. 구체적인 질문: “정책 효과 외의 변경이 섞였는가?”, “이 결과 해석을 로그가 뒷받침하는가?”

검토 이후 routine 수정·집계·문서 작업은 Sol로 이어간다.
반복 benchmark 실행 자체에는 LLM이 필요하지 않다.

