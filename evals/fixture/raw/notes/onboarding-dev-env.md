# 신규 입사자 개발 환경 메모

- 개발 DB 접속은 VPN 필수, 계정은 DBA에게 요청
- 로컬에서 JEUS 대신 내장 톰캣으로 띄움 (`./gradlew bootRun -Pprofile=local`)
- 운영 서버 접근은 bastion 경유만 가능
