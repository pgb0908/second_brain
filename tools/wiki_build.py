"""raw/의 자료를 로컬 LLM으로 정리해 wiki/를 만들고, 검색용 임베딩을 갱신한다.

사용법:
    python tools/wiki_build.py            # 바뀐 raw 파일만 정리
    python tools/wiki_build.py --all      # 전체 다시 정리 (프롬프트를 고친 뒤)
    python tools/wiki_build.py --root DIR # 다른 폴더의 raw/·wiki/ 사용 (실험용)

결과:
    wiki/pages/<raw 경로>.md  자료별 위키 페이지 (생성 전용, 직접 고치지 않는다)
    wiki/index.md             태그별 주제 목차
    wiki/.index/index.json    해시, 위키 메타데이터, 임베딩 (git 제외)
"""

import argparse
import json
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import brain as sb  # noqa: E402

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
GEN_MODEL = os.environ.get("GEN_MODEL", "gemma4:e4b-it-qat")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")
MAX_SOURCE_CHARS = 8000  # 이보다 긴 자료는 앞부분만 정리에 쓴다 (근거 발췌는 전체에서 한다)

PROMPT = """다음 자료를 나중에 다시 찾아 읽고, 조건으로 걸러 볼 수 있게 정리하라.
- 자료에 있는 내용만 쓴다. 자료에 없는 원인이나 조치를 지어내지 않는다. 해당하는 내용이 없으면 빈 배열이나 빈 문자열로 둔다.
- title: 무엇에 대한 자료인지 한 줄 (한국어)
- kind: 장애, 메모, 문서, 로그, 회의, 기타 중 하나
- status: 해결해야 할 문제를 다루는 자료면 "해결" 또는 "미해결". 문제가 아닌 자료(문서, 절차, 학습 메모 등)는 "해당없음"
- date: 사건이 일어난 날이나 작성한 날 (YYYY-MM-DD). 자료나 파일 이름에 날짜가 없으면 빈 문자열
- summary: 2~3문장 요약
- systems: 자료에 나오는 제품, 시스템, 서버 이름 (예: JEUS, WebtoB, Oracle, settle1)
- tags: 이 자료의 핵심 주제 2~5개. 자료 본문에 직접 나오는 제품명·기술·문제 유형만 쓴다 (예: JEUS, 커넥션풀, SSL 인증서)
  - "성능 저하", "장애", "문서"처럼 어떤 자료에나 붙을 수 있는 넓은 말은 쓰지 않는다
  - 아래 기존 태그는 표기를 맞추기 위한 참고다. 같은 뜻의 태그를 새로 만들 때만 기존 표기를 쓰고, 내용과 상관없는 기존 태그를 붙이지 않는다
- symptoms, causes, actions: 증상, 원인, 조치. 각 항목은 짧은 문장
- keywords: 사람이 이 자료를 찾을 때 쓸 만한 다른 표현 15~30개. 동의어, 한글/영문 표기, 상위 개념, 증상을 묘사하는 말

기존 태그 (표기 참고용): {known_tags}

자료 경로: {path}
자료:
<<<
{text}
>>>"""

# 같은 대상을 가리키는 표기를 하나로 맞춘다 (소문자로 비교)
ALIASES = {"제우스": "JEUS", "웹투비": "WebtoB", "오라클": "Oracle", "레디스": "Redis", "카프카": "Kafka",
           "엔진엑스": "nginx", "도커": "Docker", "쿠버네티스": "Kubernetes", "k8s": "Kubernetes"}


def normalize_tags(tags: list[str], known: dict[str, str]) -> list[str]:
    """별칭을 표준 표기로 바꾸고, 대소문자만 다른 기존 태그는 기존 표기를 쓴다."""
    out = []
    for t in tags:
        t = t.strip().lstrip("#")
        if not t:
            continue
        t = ALIASES.get(t.lower(), t)
        t = known.get(t.lower(), t)
        known.setdefault(t.lower(), t)
        if t not in out:
            out.append(t)
    return out


SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "kind": {"type": "string", "enum": ["장애", "메모", "문서", "로그", "회의", "기타"]},
        "status": {"type": "string", "enum": ["해결", "미해결", "해당없음"]},
        "date": {"type": "string"},
        "summary": {"type": "string"},
        "systems": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "symptoms": {"type": "array", "items": {"type": "string"}},
        "causes": {"type": "array", "items": {"type": "string"}},
        "actions": {"type": "array", "items": {"type": "string"}},
        "keywords": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "kind", "status", "date", "summary", "systems", "tags", "symptoms", "causes",
                 "actions", "keywords"],
}


def summarize(path: str, text: str, known: dict[str, str]) -> dict:
    tags, _ = sb.parse_frontmatter(text)
    known_list = ", ".join(sorted(known.values(), key=str.lower)[:80]) or "(없음)"
    prompt = PROMPT.format(path=path, text=text[:MAX_SOURCE_CHARS], known_tags=known_list)
    r = requests.post(f"{OLLAMA}/api/chat", timeout=(5, 900), json={
        "model": GEN_MODEL, "stream": False, "think": False, "format": SCHEMA,
        "options": {"num_ctx": 8192, "temperature": 0.2},
        "messages": [{"role": "user", "content": prompt}],
    })
    r.raise_for_status()
    info = json.loads(r.json()["message"]["content"])
    # 원본 frontmatter의 태그는 그대로 살린다
    info["tags"] = normalize_tags([*tags, *info.get("tags", [])], known)[:8]
    info["systems"] = normalize_tags(info.get("systems", []), known)[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", info.get("date", "")):
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", path)  # 파일 이름의 날짜로 대신한다
        info["date"] = "-".join(m.groups()) if m else ""
    return info


def page_path(raw_rel: str) -> str:
    return os.path.join("pages", os.path.splitext(raw_rel)[0] + ".md")


def render_page(raw_rel: str, digest: str, info: dict) -> str:
    depth = raw_rel.count("/") + 2  # wiki/pages/<...>/ 에서 저장소 루트까지
    link = "../" * depth + "raw/" + raw_rel
    tags = ", ".join(json.dumps(t, ensure_ascii=False) for t in info["tags"])
    out = [
        "---",
        f"source: raw/{raw_rel}",
        f"source_hash: {digest}",
        f"kind: {info['kind']}",
        f"status: {info.get('status', '')}",
        f"date: {info.get('date', '')}",
        "systems: [" + ", ".join(json.dumps(t, ensure_ascii=False) for t in info.get("systems", [])) + "]",
        f"tags: [{tags}]",
        f"generated: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
        f"model: {GEN_MODEL}",
        "---",
        "",
        f"# {info['title']}",
        "",
        "> 자동 생성 문서입니다. 직접 고치지 말고 원본을 고친 뒤 `python tools/wiki_build.py`를 실행하세요.",
        f"> 원본: [raw/{raw_rel}]({link})",
        "",
        "## 요약",
        "",
        info["summary"],
    ]
    for key, name in (("symptoms", "증상"), ("causes", "원인"), ("actions", "조치")):
        if info.get(key):
            out += ["", f"## {name}", ""] + [f"- {x}" for x in info[key]]
    if info.get("keywords"):
        out += ["", "## 찾을 때 쓸 만한 표현", "", ", ".join(info["keywords"])]
    return "\n".join(out) + "\n"


def page_embed_text(info: dict) -> str:
    parts = [info["title"], info["summary"], " ".join(info["tags"]), " ".join(info.get("systems", [])),
             *info.get("symptoms", []), *info.get("causes", []), *info.get("actions", []),
             ", ".join(info.get("keywords", []))]
    return "\n".join(p for p in parts if p)


def render_index(files: dict) -> str:
    by_tag: dict[str, list] = {}
    for rel, e in files.items():
        for t in e.get("tags") or ["태그 없음"]:
            by_tag.setdefault(t, []).append((e["title"], e["page"], rel))
    out = ["# 주제 목차", "",
           "> 자동 생성 문서입니다. `python tools/wiki_build.py`가 위키 페이지의 태그로 만듭니다.", "",
           f"자료 {len(files)}개, 주제 {len(by_tag)}개", ""]
    for tag in sorted(by_tag, key=lambda t: (-len(by_tag[t]), t.lower())):
        out += [f"## {tag}", ""]
        for title, page, rel in sorted(by_tag[tag]):
            out.append(f"- [{title}]({page}) — `raw/{rel}`")
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    ap.add_argument("--all", action="store_true", help="바뀌지 않은 자료도 다시 정리")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    raw_dir, wiki_dir = os.path.join(root, "raw"), os.path.join(root, "wiki")
    index_path = os.path.join(wiki_dir, ".index", "index.json")
    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    try:
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        index = {"files": {}}
    files = index["files"]
    if index.get("embed_model") not in (None, EMBED_MODEL):
        print(f"임베딩 모델이 바뀌어 전체를 다시 만듭니다 ({index['embed_model']} → {EMBED_MODEL})")
        files.clear()
    index["embed_model"] = EMBED_MODEL

    current = sb.list_raw(raw_dir)
    removed = [rel for rel in files if rel not in current]
    for rel in removed:
        try:
            os.remove(os.path.join(wiki_dir, files[rel]["page"]))
        except OSError:
            pass
        del files[rel]

    todo = []
    for rel in current:
        with open(os.path.join(raw_dir, rel), "rb") as f:
            digest = sb.file_hash(f.read())
        if args.all or files.get(rel, {}).get("hash") != digest:
            todo.append((rel, digest))

    known: dict[str, str] = {}
    for e in files.values():
        for t in [*e.get("tags", []), *e.get("systems", [])]:
            known.setdefault(t.lower(), t)
    print(f"raw {len(current)}개 · 정리할 자료 {len(todo)}개 · 삭제 {len(removed)}개")
    failed = []
    for n, (rel, digest) in enumerate(todo, 1):
        text = sb.read_text(os.path.join(raw_dir, rel))
        t = time.monotonic()
        try:
            info = summarize(rel, text, known)
            chunks = sb.chunk_text(text)
            vecs = sb.embed(OLLAMA, EMBED_MODEL, [page_embed_text(info), *chunks], timeout=600)
        except (requests.RequestException, ValueError, KeyError) as e:
            print(f"  [{n}/{len(todo)}] 실패 raw/{rel}: {type(e).__name__}: {e}")
            failed.append(rel)
            continue
        page = page_path(rel)
        full = os.path.join(wiki_dir, page)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(render_page(rel, digest, info))
        old_page = files.get(rel, {}).get("page")
        if old_page and old_page != page:
            try:
                os.remove(os.path.join(wiki_dir, old_page))
            except OSError:
                pass
        files[rel] = {
            "hash": digest, "page": page, "title": info["title"], "kind": info["kind"], "tags": info["tags"],
            "status": info.get("status", ""), "date": info.get("date", ""), "systems": info.get("systems", []),
            "summary": info.get("summary", ""),
            "page_vec": [round(x, 6) for x in sb.normalize(vecs[0])],
            "chunks": [{"text": c, "vec": [round(x, 6) for x in sb.normalize(v)]} for c, v in zip(chunks, vecs[1:])],
        }
        # 중간에 멈춰도 끝난 자료는 남도록 매번 저장한다
        tmp = index_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False)
        os.replace(tmp, index_path)
        print(f"  [{n}/{len(todo)}] {time.monotonic() - t:5.1f}초  raw/{rel} → wiki/{page}")

    tmp = index_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False)
    os.replace(tmp, index_path)
    with open(os.path.join(wiki_dir, "index.md"), "w", encoding="utf-8") as f:
        f.write(render_index(files))
    print(f"완료: 위키 {len(files)}개" + (f", 실패 {len(failed)}개 (다시 실행하면 재시도)" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
