---
tags: [WebtoB, JEUS, HTTP]
---
# 대용량 POST 본문 일부 유실

## 증상
정산 파일 업로드(수 MB) 요청 중 일부에서 WAS가 받은 본문이 Content-Length보다 짧음.

## 원인
WebtoB keep-alive timeout(60초)이 JEUS(30초)보다 길어서, JEUS가 이미 닫은 연결에 WebtoB가 요청을 재사용함.

## 조치
WebtoB KeepAliveTimeout을 25초로 낮춤 (WAS보다 짧게).
