---
tags: [JEUS, 커넥션풀, 장애]
---
# 2026-09-03 정산 API 응답 지연 (JEUS 데이터소스 풀 고갈)

## 증상
- 14:10부터 정산 조회 API 평균 응답 200ms → 8초
- JEUS 모니터링에서 `settleDS` active connection 30/30
- 일부 요청은 `Cannot get a connection, pool error Timeout waiting for idle object`

## 원인
월말 대사 배치가 같은 데이터소스를 쓰면서 커넥션을 오래 점유했다. 배치 쿼리 하나가 40초 이상 걸림.

## 조치
- 배치 전용 데이터소스 `batchDS` 분리 (max 10)
- `settleDS` max pool 30 → 50
- 재기동 없이 JEUS 콘솔에서 데이터소스 설정 반영

## 남은 일
배치 쿼리 튜닝은 다음 스프린트로.
