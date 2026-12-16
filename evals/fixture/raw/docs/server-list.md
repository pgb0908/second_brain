# 운영 서버 목록

| 이름 | 역할 | IP | 비고 |
|---|---|---|---|
| web1, web2 | WebtoB | 10.1.1.11~12 | |
| settle1, settle2 | JEUS 정산 | 10.1.2.15~16 | settleDS, batchDS |
| pay1, pay2 | JEUS 결제 | 10.1.2.21~22 | |
| db1 | Oracle 19c | 10.1.3.10 | RAC 아님 |
| redis1 | Redis 7 | 10.1.4.10 | 캐시 전용 |
