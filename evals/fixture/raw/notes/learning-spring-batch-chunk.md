# Spring Batch chunk 처리 정리 (공부 메모)

- chunk size만큼 read/process 후 한 번에 write, 트랜잭션도 chunk 단위
- chunk가 크면 커밋 횟수는 줄지만 락 유지 시간과 undo 사용량이 늘어남 → ORA-01555 위험
- 우리 정산 배치는 chunk 1000이 적당했음 (8월 장애 이후 5000 → 1000)
