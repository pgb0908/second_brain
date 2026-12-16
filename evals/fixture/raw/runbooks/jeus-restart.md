# JEUS 운영 서버 재기동

```bash
# 1. 트래픽 빼기 (L4에서 해당 서버 disable)
# 2. 정상 종료
jeusadmin -u administrator -f ~/.jeus/pw stopServer -server settle1
# 3. 기동
jeusadmin -u administrator -f ~/.jeus/pw startServer -server settle1
# 4. 헬스체크
curl -s http://10.1.2.15:8080/health
# 5. L4 enable
```
주의: settle1, settle2를 동시에 내리지 않는다.
