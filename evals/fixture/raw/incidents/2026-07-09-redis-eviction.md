---
tags: [Redis, 캐시]
---
# 가맹점 정보 캐시가 갑자기 비는 현상

## 원인
maxmemory 2GB 도달, allkeys-lru로 자주 안 쓰는 가맹점 키가 축출됨. 세션 데이터까지 같은 Redis에 넣고 있었음.

## 조치
세션은 별도 DB로 분리, 캐시 TTL 24시간 → 6시간, maxmemory 4GB.
