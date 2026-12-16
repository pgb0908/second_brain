# 장애 대응 절차

1. #ops-settle에 장애 선언 (증상, 시작 시각, 영향 범위)
2. 담당자 1명 지정, 나머지는 조사 보조
3. 먼저 확인할 것
   - JEUS 데이터소스 active/idle (커넥션 풀 고갈 이력 많음)
   - DB 락 세션 (`v$session` blocking_session)
   - 게이트웨이 circuit 상태
4. 복구 우선, 원인 분석은 복구 후
5. 48시간 안에 장애 리뷰 회의
