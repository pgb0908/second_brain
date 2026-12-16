# 데이터 처리 파이프라인

자료가 들어와서 위키가 되고, 질문에 답하기까지의 처리를 경우별로 정리한다. 전체 구조는 [설계 문서](../SECOND_BRAIN_ARCHITECTURE.md)를 본다.

## 구성 요소

| 구성 | 역할 |
|---|---|
| UI (`app/app.py`) | 자료 저장, 위키 생성 실행·관찰, 채팅 |
| 생성 작업 (`tools/wiki_build.py`) | 바뀐 raw만 골라 Gemma로 정리하고 임베딩. 한 번에 하나만 실행 |
| 검색 (`app/brain.py`) | 질문 계획, 조건 거르기, 임베딩 검색, 근거 발췌, 답변·목록 |
| `raw/` | 원본 |
| `wiki/pages/`, `wiki/index.md` | 자료별 위키 페이지, 주제 목차 |
| `wiki/.index/index.json` | raw 해시, 메타데이터(종류, 상태, 날짜, 시스템, 태그, 요약), 위키·raw 조각 임베딩 |

생성 작업의 상태는 UI 프로세스 안에 두 개만 있다.

- **실행 중:** `wiki_build.py` 프로세스가 돌고 있는지
- **한 번 더:** 실행 중에 새 요청이 들어왔는지 (요청이 몇 번이든 표시는 하나)

## 1. UI에서 저장 (텍스트 또는 파일)

```mermaid
sequenceDiagram
    actor U as 사용자
    participant UI as UI
    participant R as raw/
    participant B as 생성 작업
    participant O as Ollama
    participant W as wiki/

    U->>UI: 저장 (텍스트 또는 파일)
    UI->>UI: 파일 이름 정리, raw/ 밖 경로 거부
    alt 같은 이름이 있고 덮어쓰기 꺼짐
        UI-->>U: 저장 거부
    else 저장 가능
        UI->>R: 파일 저장 (태그가 있으면 frontmatter)
        UI->>B: 생성 요청
        UI-->>U: 저장 완료 (바로 검색 가능)
        B->>R: raw 전체 해시 비교
        loop 바뀐 파일마다 (약 30초)
            B->>O: Gemma 정리 (JSON 스키마: 요약, 종류, 상태, 날짜, 시스템, 태그 등)
            B->>B: 태그 표기 통일 (기존 태그·별칭)
            B->>O: bge-m3 임베딩 (위키 페이지 + raw 조각)
            B->>W: 위키 페이지 저장
            B->>W: index.json 저장 (파일마다)
        end
        B->>W: 주제 목차 갱신
    end
```

## 2. 연속 저장

생성 작업은 하나만 돈다. 실행 중에 들어온 요청은 "한 번 더" 표시만 남기고, 끝난 뒤 raw를 다시 훑어 그사이 들어온 파일을 모두 정리한다.

```mermaid
stateDiagram-v2
    state "대기" as idle
    state "실행 중" as running
    state "실행 중 + 한 번 더" as again
    [*] --> idle
    idle --> running: 생성 요청
    running --> again: 생성 요청 (표시만 남김)
    again --> again: 생성 요청 (이미 표시됨)
    running --> idle: 끝남
    again --> running: 끝남, raw 다시 훑어 재실행
```

예: A, B, C를 연달아 저장하면

```mermaid
gantt
    title 연속 저장 처리 (A 0초, B 2초, C 5초에 저장)
    dateFormat ss
    axisFormat %S초
    section 저장
    A 저장 :milestone, ma, 00, 0s
    B 저장 :milestone, mb, 02, 0s
    C 저장 :milestone, mc, 05, 0s
    section 생성 작업
    1회차 · 대상 [A] :a1, 00, 30s
    2회차 · 대상 [B, C] :a2, after a1, 60s
```

- **누락 없음:** 재실행할 때 raw 전체를 해시로 비교한다.
- **중복 없음:** 저장이 몇 번이든 실행은 최대 두 번(지금 도는 것과 한 번 더)이고, 이미 정리된 파일은 해시가 같아 건너뛴다.
- **정리 중인 파일을 또 고친 경우:** 다음 차례에 해시가 달라 다시 정리한다. 마지막 내용이 위키에 남는다.

## 3. VS Code로 raw를 직접 편집

UI는 파일 변경을 감시하지 않는다. 자동 정리는 되지 않지만 검색은 바로 된다.

```mermaid
flowchart TD
    A[VS Code로 raw/ 파일 추가·수정] --> B{위키 생성을 실행했나}
    B -- 아니요 --> C[질문할 때 바로 임베딩해서 검색<br/>출처에 '위키 갱신 필요' 표시]
    B -- "예 (위키 탭 버튼 또는 터미널)" --> D[생성 작업: 바뀐 파일만 정리]
    D --> E[위키 페이지·임베딩 최신]
```

## 4. raw 파일 삭제

```mermaid
flowchart LR
    A[raw/ 파일 삭제] --> B[다음 생성 작업]
    B --> C[index.json에 있는데 raw에 없는 파일 찾기]
    C --> D[위키 페이지 삭제]
    D --> E[index.json에서 제거, 주제 목차 갱신]
    A -.생성 전에도.-> F[검색은 raw 목록 기준이라<br/>지운 파일은 바로 검색에서 빠짐]
```

## 5. 질문

질문을 이해하는 일은 규칙이 아니라 LLM이 맡는다. 답변 전에 Gemma가 최근 대화와 질문을 읽고 **검색 계획**(JSON)을 낸다.

| 계획 항목 | 뜻 | 예 |
|---|---|---|
| `need_search` | 업무 기록을 찾아야 하는가 | "안녕" → false |
| `mode` | `answer`(사실·방법) 또는 `list`(모아 보기·세기) | "하나 밖에 없어?" → list |
| `query` | 대화 맥락을 반영한 혼자서도 뜻이 통하는 검색 문장 | "그때 조치는?" → "WebtoB 본문 유실 조치" |
| `tags`, `kinds` | 기존 태그와 기록 종류로 범위 좁히기 | "Oracle 장애 전부" → Oracle, 장애 |
| `status` | 해결 / 미해결 | "아직 해결 안 된 거" → 미해결 |
| `since`, `until` | 기간 (오늘 날짜 기준) | "지난달" → 2026-11-01 ~ 2026-11-30 |

```mermaid
flowchart TD
    Q[질문 + 최근 대화] --> S{자료 검색 켜짐?}
    S -- 아니요 --> P[일반 대화: 최근 대화와 함께 Gemma]
    S -- 예 --> PL[질문 계획 LLM<br/>기존 태그 목록과 오늘 날짜를 함께 줌]
    PL -- 실패 --> FB[질문을 그대로 검색어로 사용]
    PL --> N{need_search?}
    N -- false --> P
    N -- true --> F{조건이 있나<br/>tags · kinds · status · 기간}
    FB --> F
    F -- 있음 --> FM[index.json 메타데이터로 거르기]
    FM --> FE{맞는 자료가 있나}
    FE -- 없음 --> NOF[조건을 빼고 뜻으로 찾기<br/>'정확히 맞는 기록 없음' 안내]
    FE -- 있음 --> M{mode}
    F -- 없음 --> M
    NOF --> M
    M -- list --> L1{조건으로 걸렀나}
    L1 -- 예 --> L2[걸러진 자료 전부, 날짜 최신순]
    L1 -- 아니요 --> L3[임베딩으로 넓게 찾기<br/>0.5 이상, 1위와 0.15 이내, 최대 10개]
    L2 --> T[표로 답변: 날짜 · 상태 · 제목 · 요약 · 원본<br/>모델을 거치지 않음]
    L3 --> T
    M -- answer --> A1[임베딩 검색<br/>0.5 이상, 1위와 0.08 이내, 최대 3개]
    A1 --> H{고른 자료가 있나}
    L3 -. 0건 .-> NF
    H -- 없음 --> NF[모델 호출 없이 '찾지 못했습니다']
    H -- 있음 --> X[raw 조각에서 근거 발췌, 총 800토큰]
    X --> G[Gemma 스트리밍 답변]
    G --> C[답변이 인용한 번호만 출처로 표시]
```

임베딩 검색은 어느 경로든 같다. raw 파일마다 위키 페이지와 raw 조각의 유사도 중 가장 높은 값을 점수로 쓰고, 위키에 없거나 바뀐 파일은 질문할 때 바로 임베딩한다("위키 갱신 필요" 표시). 임베딩 모델을 쓸 수 없으면 키워드 검색으로 대신한다.

### 질문 예

```mermaid
sequenceDiagram
    actor U as 사용자
    participant PL as 질문 계획 (Gemma)
    participant I as index.json
    participant E as 임베딩 검색
    participant G as 답변 (Gemma)

    U->>PL: "webtob 이슈 말해봐"
    PL-->>E: answer · query "WebtoB 관련 이슈"
    E->>G: 근거 3개 이하
    G-->>U: 답변 + 출처
    U->>PL: "하나 밖에 없어?" (+ 앞 대화)
    PL-->>I: list · tags [WebtoB]
    I-->>U: WebtoB 태그 자료 전부를 표로
    U->>PL: "리액트 렌더링 이슈는?" (+ 앞 대화)
    PL-->>E: answer · query "리액트 렌더링 이슈" (새 주제라 앞 대화를 섞지 않음)
    E-->>U: 0건 → "찾지 못했습니다"
```

질문 계획 때문에 질문마다 LLM 호출이 한 번 늘어난다. 목록 답변은 모델을 거치지 않아 오히려 빠르다.

## 6. 전체 다시 생성

정리 프롬프트를 고치거나 임베딩 모델을 바꿨을 때 쓴다.

```mermaid
flowchart LR
    A["'전체 다시 생성' 체크 후 위키 생성<br/>또는 wiki_build.py --all"] --> B[해시와 상관없이 모든 raw 정리]
    M[임베딩 모델 변경 감지] --> B
    B --> C[위키 페이지·임베딩 전부 새로 씀]
```

실행 중에 요청하면 지금 작업이 끝난 뒤 전체 다시 생성으로 이어서 실행한다.

## 7. 실패와 중단

```mermaid
flowchart TD
    A[파일 정리 중 오류<br/>Ollama 응답 없음, JSON 파싱 실패 등] --> B[그 파일만 건너뜀, 나머지 계속]
    B --> C[index.json에 반영되지 않음]
    C --> D[다음 실행 때 해시가 달라 다시 시도]
    E[UI 종료·PC 종료로 중단] --> F[파일마다 index.json을 저장했으므로<br/>끝난 파일은 유지]
    F --> D
```

## 알아 둘 점

- 정리와 답변이 같은 Gemma를 쓴다. 자료를 한꺼번에 많이 넣으면 정리가 끝날 때까지 채팅이 느려진다.
- 8,000자를 넘는 자료는 앞부분만 정리에 쓴다. 근거 발췌와 조각 임베딩은 전체를 쓴다.
- `raw/`와 `wiki/`는 git에서 제외한다. 위키와 임베딩은 `raw/`만 있으면 다시 만들 수 있다.
