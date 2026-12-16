# Keep-Alive timeout 설정 원칙 (사내 위키에서 복사)

프록시/웹서버의 keep-alive timeout은 항상 뒤단(WAS)보다 짧게 둔다.
뒤단이 먼저 닫은 연결을 앞단이 재사용하면 connection reset이나 본문 유실이 생긴다.

| 구간 | 권장값 |
|---|---|
| L4 → WebtoB | 120초 |
| WebtoB → JEUS | 25초 (JEUS 30초보다 짧게) |
