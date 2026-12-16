# 11/19 가맹점 정보 캐시 방식 결정

후보: Redis 유지 vs 로컬 캐시(Caffeine)

- 가맹점 정보는 하루 몇 번만 바뀜, 서버 4대
- Redis 장애(7월 축출 건) 시 전체 영향
- 결정: 로컬 Caffeine(TTL 10분) + 변경 시 Kafka 이벤트로 무효화. Redis는 세션 전용으로
