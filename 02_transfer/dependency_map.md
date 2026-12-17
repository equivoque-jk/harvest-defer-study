# 실험 간 의존 관계

각 ZIP은 독립적으로 풀 수 있다. `--experiment`는 해당 단계가 든 **자료 묶음**을 선택한다. 앞선 실험을 다시 생성하는 데 필요한 모든 단계까지 내려받으려면 `--all`을 쓴다.

| 단계 | 무엇을 이어받았나 | 직접 열어 볼 기록 |
| --- | --- | --- |
| Baseline·초기·확장 | Harvest 기준 소스와 입력 | [기준 검증](../conference/B/docs/baseline_audit.md) |
| A | 확장 A0와 정확한 0 회전 제거 A1 | [A](../conference/B/results/followup/A/README.md) |
| B | A1을 고정하고 공급 간격 변경 | [B](../conference/B/results/followup/B/README.md) |
| C | A·B의 입력과 원래 방향 자료 | [C](../conference/B/results/followup/C/README.md) |
| D | A·B에서 고정한 입력과 CL·KCL 640회 재사용 | [D](../conference/B/results/followup/D/README.md) |
| E | D에서 관측한 최초 분기와 P3 구조 | [E](../conference/B/results/followup/E/README.md) |
| F | D와 E의 비교 기준, 새 seed 및 반복 교정 | [F](../conference/B/results/followup/F/README.md) |
| G0·G1 | F의 KCL-P3, 최초 중심 선택 변경 | [G](../conference/B/results/followup/G/README.md) |
| G2 | G0 기준 경로의 두 번째 이후 기회별 BC 완주 | [G2](../conference/B/results/followup/G2/README.md) |
| G2b | G0·G2의 완주 시간과 한 step 가상 배선 | [G2b](../conference/B/results/followup/G2b/README.md) |
| G2c | G2b 특징·예측·정답과 D 분할별 검증 예측 | [G2c](../conference/B/results/followup/G2c/README.md) |
| G2d | G2b의 두 완주 시간과 G2c의 고정 행동을 쓸 예정 | [1안](../conference/B/plans/G2d_large_loss_characteristics.md) |

## 자주 쓰는 조합

- **문서 검토**에는 저장소 또는 피드백 ZIP으로 시작한다.
- **B의 defer 빈도 재계산**은 `--experiment B`를 사용한다.
- **G2c 독립 검산 또는 G2d 기획**은 `--experiment G2d`를 사용한다. 04를 선택하는 별칭이며 G2d 실험 결과가 들어 있다는 뜻은 아니다.
- **A–G2c 전체 이관 및 이전 단계까지 추적**은 `--all`을 사용한다. 재현할 때 [새 출력 경로](reproduction_guide.md)를 사용한다.
