# 그림으로 보는 실험 순서

[검토 가이드](../README.md) · [수치와 원본 표](../key_results/README.md)

## 1. 같은 경로 크기 기준에 어떤 정보를 더했나

![D의 사슬 길이와 혼잡도 추가 효과](../../conference/B/results/followup/D/figures/primary_ko.png)

[실험 D](../../conference/B/reports/B_experiment_D.md)에서 L을 기준으로 K와 C를 각각 추가했다. 각 행은 40회로 × 두 배치다. 같은 정보를 쓸 때 어느 쪽을 먼저 비교할지는 KCL과 CKL의 별도 대조로 판단한다.

## 2. 잎 하나만 남기는 판단을 고치면 충분한가

![F에서 관찰한 정책별 평균](../../conference/B/results/followup/F/figures/policy_means.png)

[실험 F](../../conference/B/reports/B_experiment_F.md)의 새 F1 입력에서는 KCL-P3 반복 교정으로 평균 5.875 step을 줄였다. QAOA에서는 CL과의 격차가 아직 남았다.

## 3. 한 번의 선택에 미래 정보가 얼마나 유용한가

![G2b 선택 방식별 차이](../../conference/B/results/followup/G2b/figures/policy.png)

[실험 G2b](../../conference/B/reports/B_experiment_G2b.md)의 기준선은 후속 기회 한 곳에서 두 잎을 함께 고르는 정책이다. 구간은 같은 회로의 두 배치를 함께 재표집했다.

## 4. 중심을 덜 보호했을 때

![G2c의 보호 빈도와 고정 BC 대비 단축량](../../conference/B/results/followup/G2c/figures/threshold.png)

[실험 G2c](../../conference/B/reports/B_experiment_G2c.md)의 주 비교는 0.25 행이다. [보호율을 맞춘 순위 대조 그림](../../conference/B/results/followup/G2c/figures/rank.png)에서는 각 조건에 같은 비율을 부여했으므로 정책별 보호 건수를 맞춘 상한과 구별한다.
