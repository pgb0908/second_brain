"""Second Brain UI: 채팅, 자료 입력, 위키 생성, 자료 보기.

실행: .venv/bin/python app/app.py  →  http://127.0.0.1:7860
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import gradio as gr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brain  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
RAW = os.path.join(ROOT, "raw")
WIKI = os.path.join(ROOT, "wiki")
BUILD_SCRIPT = os.path.join(ROOT, "tools", "wiki_build.py")
INDEX = brain.Index()

# ---------------------------------------------------------------------------
# 채팅
# ---------------------------------------------------------------------------


def chat(message, history, use_search):
    try:
        yield from brain.answer(ROOT, history, message, INDEX, use_search=use_search)
    except Exception as e:  # Ollama가 꺼져 있는 경우 등
        yield f"오류가 발생했습니다: {type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# 자료 입력
# ---------------------------------------------------------------------------

SAFE_NAME = re.compile(r"[^0-9A-Za-z가-힣._ \-]")


def folders() -> list[str]:
    out = [""]
    for dirpath, dirnames, _ in os.walk(RAW):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel = os.path.relpath(dirpath, RAW)
        if rel != ".":
            out.append(rel)
    return out


def target_path(folder: str, name: str) -> str:
    """raw/ 밖으로 나가는 경로를 막는다."""
    folder = (folder or "").strip().strip("/")
    path = os.path.realpath(os.path.join(RAW, folder, name))
    if not path.startswith(os.path.realpath(RAW) + os.sep):
        raise ValueError("raw/ 밖에는 저장할 수 없습니다.")
    return path


def clean_name(name: str) -> str:
    return SAFE_NAME.sub("", name.replace("/", "-").replace("\\", "-")).strip(" .")


def save_text(folder, name, tags, content, overwrite):
    content = (content or "").strip()
    if not content:
        return "내용이 비어 있습니다.", gr.update()
    name = clean_name((name or "").strip())
    if not name:
        first = content.splitlines()[0].lstrip("# ").strip()
        name = clean_name(first)[:40].strip(" .") or "메모"
    if not name.endswith(brain.RAW_EXTS):
        name += ".md"
    try:
        path = target_path(folder, name)
    except ValueError as e:
        return str(e), gr.update()
    if os.path.exists(path) and not overwrite:
        return f"`{os.path.relpath(path, ROOT)}`이(가) 이미 있습니다. 덮어쓰려면 '덮어쓰기'를 켜세요.", gr.update()
    tag_list = [t.strip() for t in re.split(r"[,\n]", tags or "") if t.strip()]
    if tag_list and name.endswith(".md") and not content.startswith("---"):
        content = "---\ntags: [" + ", ".join(tag_list) + "]\n---\n\n" + content
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content + "\n")
    start_build()
    return (f"저장했습니다: `{os.path.relpath(path, ROOT)}`. 바로 검색할 수 있고, "
            "위키는 백그라운드에서 정리합니다(자료 하나에 30초 정도). 진행 상황은 '위키' 탭에서 볼 수 있습니다."), \
        gr.update(choices=folders())


def save_files(files, folder, overwrite):
    if not files:
        return "파일을 선택하세요.", gr.update()
    done, skipped = [], []
    for src in files:
        name = clean_name(os.path.basename(src))
        if not name.endswith(brain.RAW_EXTS):
            skipped.append(f"{name} (지원하지 않는 형식)")
            continue
        try:
            path = target_path(folder, name)
        except ValueError as e:
            return str(e), gr.update()
        if os.path.exists(path) and not overwrite:
            skipped.append(f"{name} (이미 있음)")
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copyfile(src, path)
        done.append(os.path.relpath(path, ROOT))
    msg = ""
    if done:
        start_build()
        msg += "저장했습니다: " + ", ".join(f"`{d}`" for d in done) + ". 위키는 백그라운드에서 정리합니다."
    if skipped:
        msg += ("\n\n" if msg else "") + "건너뜀: " + ", ".join(skipped)
    return msg, gr.update(choices=folders())


# ---------------------------------------------------------------------------
# 위키 생성
# ---------------------------------------------------------------------------

_build = {"proc": None, "log": "", "pending": False, "pending_all": False}
_build_lock = threading.Lock()


def start_build(rebuild_all: bool = False) -> subprocess.Popen:
    """위키 생성을 백그라운드에서 시작한다. 동시에 하나만 돈다.

    이미 돌고 있으면 끝난 뒤 한 번 더 돌도록 예약한다. 실행 중에 저장된 자료도 빠지지 않게 하기 위해서다.
    """
    with _build_lock:
        proc = _build["proc"]
        if proc is not None and proc.poll() is None:
            _build["pending"] = True
            _build["pending_all"] = _build["pending_all"] or rebuild_all
            return proc
        cmd = [sys.executable, "-u", BUILD_SCRIPT, "--root", ROOT] + (["--all"] if rebuild_all else [])
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
        _build.update(proc=proc, log=_build["log"] if _build["pending"] else "", pending=False, pending_all=False)
        threading.Thread(target=_read_output, args=(proc,), daemon=True).start()
        return proc


def _read_output(proc):
    for line in proc.stdout:
        _build["log"] += line
    proc.wait()
    _build["log"] += "완료\n" if proc.returncode == 0 else f"종료 코드 {proc.returncode}\n"
    with _build_lock:
        again, again_all = _build["pending"], _build["pending_all"]
    if again:
        _build["log"] += "\n(실행 중에 저장된 자료가 있어 한 번 더 정리합니다)\n"
        start_build(again_all)


def building() -> bool:
    proc = _build["proc"]
    return (proc is not None and proc.poll() is None) or _build["pending"]


def run_build(rebuild_all):
    """버튼: 위키 생성을 시작하거나, 이미 돌고 있으면 진행 상황을 보여 준다."""
    if not building():
        start_build(rebuild_all)
    elif rebuild_all:
        start_build(True)  # 끝난 뒤 전체 다시 생성 예약
    yield from watch_build()


def watch_build():
    """진행 상황을 끝날 때까지 보여 준다."""
    while True:
        yield _build["log"]
        if not building():
            time.sleep(0.3)
            yield _build["log"]
            return
        time.sleep(1)


# ---------------------------------------------------------------------------
# 자료 보기
# ---------------------------------------------------------------------------


def load_index() -> dict:
    try:
        with open(os.path.join(WIKI, ".index", "index.json"), encoding="utf-8") as f:
            return json.load(f).get("files", {})
    except (OSError, ValueError):
        return {}


def table():
    files = load_index()
    rows = []
    for rel in brain.list_raw(RAW):
        with open(os.path.join(RAW, rel), "rb") as f:
            digest = brain.file_hash(f.read())
        e = files.get(rel)
        status = "없음" if not e else ("최신" if e.get("hash") == digest else "갱신 필요")
        rows.append([rel, status, (e or {}).get("title", ""), ", ".join((e or {}).get("tags", []))])
    return rows


def refresh():
    rows = table()
    need = sum(1 for r in rows if r[1] != "최신")
    summary = f"자료 {len(rows)}개" + (f" · 위키 생성이 필요한 자료 {need}개" if need else " · 모두 최신")
    return rows, gr.update(choices=[r[0] for r in rows]), summary


def show(rel):
    if not rel:
        return "", ""
    try:
        raw_text = brain.read_text(target_path("", rel))
    except (OSError, ValueError):
        return "파일을 읽을 수 없습니다.", ""
    e = load_index().get(rel)
    wiki_md = "아직 위키가 없습니다. '위키' 탭에서 생성하세요."
    if e:
        try:
            wiki_md = brain.read_text(os.path.join(WIKI, e["page"]))
            _, wiki_md = brain.parse_frontmatter(wiki_md)  # 메타데이터는 숨긴다
        except OSError:
            pass
    return raw_text, wiki_md


def pick(evt: gr.SelectData, rows):
    """표에서 행을 누르면 그 자료를 연다."""
    try:
        return rows.iloc[evt.index[0], 0]
    except Exception:
        return gr.update()


# ---------------------------------------------------------------------------
# 화면
# ---------------------------------------------------------------------------

with gr.Blocks(title="Second Brain") as demo:
    gr.Markdown("# Second Brain")
    with gr.Tab("채팅"):
        search_box = gr.Checkbox(value=True, label="자료 검색 (끄면 일반 대화)")
        gr.ChatInterface(
            chat,
            additional_inputs=[search_box],
            chatbot=gr.Chatbot(height=560, placeholder="자료 검색을 켜면 raw/ 자료에서 근거를 찾아 답합니다."),
            textbox=gr.Textbox(placeholder="질문을 입력하세요", submit_btn=True, stop_btn=True),
        )

    with gr.Tab("자료 입력"):
        with gr.Row():
            folder = gr.Dropdown(folders(), value="", label="폴더 (raw/ 아래, 새 이름 입력 가능)",
                                 allow_custom_value=True)
            overwrite = gr.Checkbox(False, label="같은 이름이 있으면 덮어쓰기")
        with gr.Tab("텍스트"):
            name = gr.Textbox(label="파일 이름 (비우면 첫 줄로 정함, 확장자 없으면 .md)")
            tags = gr.Textbox(label="태그 (쉼표로 구분, 선택)")
            content = gr.Textbox(label="내용", lines=16, placeholder="메모, 로그, 회의 기록 등을 그대로 붙여 넣으세요")
            save_btn = gr.Button("저장", variant="primary")
        with gr.Tab("파일"):
            upload = gr.File(file_count="multiple", file_types=[".md", ".txt", ".log"], label=".md, .txt, .log")
            upload_btn = gr.Button("업로드", variant="primary")
        input_msg = gr.Markdown()
        save_btn.click(save_text, [folder, name, tags, content, overwrite], [input_msg, folder])
        upload_btn.click(save_files, [upload, folder, overwrite], [input_msg, folder])

    with gr.Tab("위키"):
        gr.Markdown("'자료 입력'에서 저장하면 자동으로 정리됩니다. VS Code로 raw/를 직접 고쳤을 때는 "
                    "'위키 생성'을 누르세요. 새로 넣거나 바뀐 자료만 정리하며, 자료 하나에 30초 정도 걸립니다.")
        with gr.Row():
            build_btn = gr.Button("위키 생성", variant="primary")
            rebuild_all = gr.Checkbox(False, label="전체 다시 생성 (프롬프트를 고친 뒤)")
        build_log = gr.Textbox(label="진행 상황", lines=18, max_lines=30, autoscroll=True)
        watch_btn = gr.Button("진행 상황 보기", scale=0)
        build_btn.click(run_build, [rebuild_all], build_log)
        watch_btn.click(watch_build, None, build_log)

    with gr.Tab("자료 보기"):
        with gr.Row():
            summary = gr.Markdown()
            refresh_btn = gr.Button("새로고침", scale=0)
        files_table = gr.Dataframe(headers=["raw 경로", "위키", "제목", "태그"], interactive=False, wrap=True)
        selected = gr.Dropdown([], label="자료 선택")
        with gr.Row():
            raw_view = gr.Textbox(label="원본 (raw)", lines=24, max_lines=40)
            wiki_view = gr.Markdown(label="위키")
        refresh_btn.click(refresh, None, [files_table, selected, summary])
        files_table.select(pick, files_table, selected)
        selected.change(show, selected, [raw_view, wiki_view])
        demo.load(refresh, None, [files_table, selected, summary])

if __name__ == "__main__":
    demo.queue().launch(server_name="127.0.0.1", server_port=int(os.environ.get("PORT", "7860")))
