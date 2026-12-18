"""
notion_to_md.py — Notion DB → Docusaurus docs 섹션 동기화

Env vars (필수):
  NOTION_TOKEN          Notion API 토큰
  NOTION_DATABASE_ID    동기화할 Notion DB ID

Env vars (선택):
  SAVE_DIR              저장 경로 (기본: docs/guide)
  STATIC_IMG_DIR        이미지 저장 경로 (기본: static/img/<SAVE_DIR 마지막 세그먼트>)
  STATIC_FILE_DIR       첨부 파일 저장 경로 (기본: static/files/<SAVE_DIR 마지막 세그먼트>)
  NOTION_PROPERTY_TITLE 제목 속성명 (기본: 제목)
  NOTION_PROPERTY_ORDER 순서 속성명, Number 타입 (기본: 순서)
  NOTION_PROPERTY_DATE  날짜 속성명, DAILY 모드용 (기본: 날짜)
  FETCH_MODE            ALL | DAILY (기본: ALL)
"""
import hashlib
import html as _html
import os
import re
import unicodedata
import sys
import json
import requests
from urllib.parse import quote, unquote, urlparse
from datetime import datetime, timezone, timedelta

_NOTION_LANG_MAP = {
    "plain text":    "text",
    "c++":           "cpp",
    "c#":            "csharp",
    "f#":            "fsharp",
    "objective-c":   "objectivec",
    "vb.net":        "vbnet",
    "visual basic":  "vbnet",
    "java/c/c++/c#": "java",
}


_NOTION_BG_COLOR_NAMES = {
    "gray_background", "brown_background", "orange_background",
    "yellow_background", "green_background", "blue_background",
    "purple_background", "pink_background", "red_background",
}


_CALLOUT_COLOR_MAP = {
    "green_background":  "tip",
    "blue_background":   "info",
    "purple_background": "info",
    "yellow_background": "warning",
    "orange_background": "warning",
    "red_background":    "caution",
    "pink_background":   "caution",
    "brown_background":  "note",
    "gray_background":   "note",
}


def _color_to_admonition(color: str) -> str:
    return _CALLOUT_COLOR_MAP.get(color, "note")


def _get_cell_bg(cell_rich_text):
    """셀의 모든 글자가 같은 Notion 배경색이면 그 이름, 아니면 None.
    일부 글자만 칠한 경우는 _rich_text_to_html 이 그 글자에만 색을 입힌다."""
    colors = {
        rt.get("annotations", {}).get("color", "default")
        for rt in cell_rich_text
        if rt.get("plain_text", "").strip()
    }
    if len(colors) == 1 and (color := colors.pop()) in _NOTION_BG_COLOR_NAMES:
        return color
    return None


def _rich_text_to_html(rich_text_list):
    """rich_text 목록 → HTML 문자열 변환 (HTML 테이블 셀 내용용)."""
    whole_cell_bg = _get_cell_bg(rich_text_list)
    parts = []
    for text in rich_text_list:
        plain = text["plain_text"]
        while (unescaped := _html.unescape(plain)) != plain:
            plain = unescaped
        ann = text.get("annotations", {})
        href = text.get("href")
        escaped = _html.escape(plain)
        if ann.get("code"):
            content = f"<code>{escaped}</code>"
        else:
            content = escaped
            if ann.get("bold") and ann.get("italic"):
                content = f"<strong><em>{content}</em></strong>"
            elif ann.get("bold"):
                content = f"<strong>{content}</strong>"
            elif ann.get("italic"):
                content = f"<em>{content}</em>"
            if ann.get("strikethrough"):
                content = f"<del>{content}</del>"
        if href:
            content = f'<a href="{_html.escape(_resolve_notion_href(href))}">{content}</a>'
        bg = ann.get("color", "default")
        if bg in _NOTION_BG_COLOR_NAMES and not whole_cell_bg:
            content = f'<span data-notion-bg="{bg}">{content}</span>'
        parts.append(content)
    return "".join(parts)


# Notion page ID → 내부 docs URL 매핑 (sync 실행 시 _build_page_link_map 으로 채워짐)
_page_id_to_internal_url: dict = {}


def _build_page_link_map(sync_map: dict) -> None:
    """sync_map 에서 Notion page ID → 내부 docs URL 매핑을 구성한다.
    parent_id 가 있는 자식 페이지만 처리 (섹션 인덱스는 스킵)."""
    _page_id_to_internal_url.clear()
    url_base = "/" + SAVE_DIR  # "docs/poc" → "/docs/poc"
    for page_id, info in sync_map.items():
        if not isinstance(info, dict):
            continue
        parent_id = info.get("parent_id")
        order = info.get("order")
        if order is None or parent_id is None:
            continue
        _page_id_to_internal_url[page_id] = f"{url_base}/{parent_id}/{order}"


def _resolve_notion_href(href: str) -> str:
    """Notion 페이지 URL을 내부 docs 경로로 변환한다. 매핑 없으면 원본 반환."""
    if not href or not href.startswith("https://www.notion.so/"):
        return href
    raw = href.rstrip("/").split("/")[-1].split("?")[0]
    if len(raw) != 32:
        return href
    pid = f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"
    return _page_id_to_internal_url.get(pid, href)


NOTION_TOKEN = os.environ["NOTION_TOKEN"]
DATABASE_ID_RAW = os.environ["NOTION_DATABASE_ID"]
SAVE_DIR = os.environ.get("SAVE_DIR", "docs/guide")
_last_seg = SAVE_DIR.rstrip("/").split("/")[-1]
STATIC_IMG_DIR = os.environ.get("STATIC_IMG_DIR", f"static/img/{_last_seg}")
STATIC_FILE_DIR = os.environ.get("STATIC_FILE_DIR", f"static/files/{_last_seg}")
NOTION_PROPERTY_TITLE = os.environ.get("NOTION_PROPERTY_TITLE", "제목")
NOTION_PROPERTY_ORDER = os.environ.get("NOTION_PROPERTY_ORDER", "순서")
NOTION_PROPERTY_DATE = os.environ.get("NOTION_PROPERTY_DATE", "날짜")
NOTION_PROPERTY_SUBITEM = os.environ.get("NOTION_PROPERTY_SUBITEM", "하위 항목")
NOTION_PROPERTY_PARENT = os.environ.get("NOTION_PROPERTY_PARENT", "상위 항목")
FETCH_MODE = os.environ.get("FETCH_MODE", "ALL")
TIMEZONE_HOURS = 9

# Blog mode: SAVE_DIR 가 'blog' 또는 'blog/'로 시작하면 blog 플러그인 frontmatter 생성
BLOG_MODE = SAVE_DIR.rstrip("/") == "blog" or SAVE_DIR.rstrip("/").startswith("blog/")
NOTION_PROPERTY_BLOG_CREATED     = os.environ.get("NOTION_PROPERTY_BLOG_CREATED", "생성 일시")
NOTION_PROPERTY_BLOG_LAST_EDITED = os.environ.get("NOTION_PROPERTY_BLOG_LAST_EDITED", "최종 편집 일시")
NOTION_PROPERTY_AUTHORS          = os.environ.get("NOTION_PROPERTY_AUTHORS", "authors")
NOTION_PROPERTY_DESCRIPTION      = os.environ.get("NOTION_PROPERTY_DESCRIPTION", "description")
NOTION_PROPERTY_TAGS             = os.environ.get("NOTION_PROPERTY_TAGS", "tags")
NOTION_PROPERTY_SLUG             = os.environ.get("NOTION_PROPERTY_SLUG", "slug")
# Docs mode 선택 속성 (없으면 frontmatter에서 생략)
NOTION_PROPERTY_DOCS_LAST_EDITED = os.environ.get("NOTION_PROPERTY_DOCS_LAST_EDITED", "최종 편집 일시")
NOTION_PROPERTY_KEYWORDS         = os.environ.get("NOTION_PROPERTY_KEYWORDS", "keywords")


SYNC_MAP_FILE = f"{SAVE_DIR}/.notion-sync.json"
# 수동 작성 구조 파일 — sync가 절대 삭제하지 않음
# _category_.json은 section root(SAVE_DIR 직하)만 보존, 하위 subdirectory는 sync가 관리
SKIP_FILES = {"overview.mdx"}


def normalize_notion_database_id(raw):
    raw = (raw or "").strip()
    if not raw:
        return raw
    if raw.lower().startswith(("http://", "https://")):
        path = urlparse(raw).path.strip("/")
        blob = "/".join(path.split("/")[-2:]) if path else ""
    else:
        blob = raw.split("?")[0]
    found = re.findall(r"[0-9a-fA-F]{32}", blob.replace("-", ""))
    if not found:
        compact = re.sub(r"[^0-9a-fA-F]", "", blob)
        if len(compact) >= 32:
            found = [compact[:32]]
    if not found:
        return raw
    h = found[0].lower()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


DATABASE_ID = normalize_notion_database_id(DATABASE_ID_RAW)

headers = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": "2022-06-28",
}


def log(msg):
    print(f"[{SAVE_DIR}] {msg}")


def verify_database_access():
    url = f"https://api.notion.com/v1/databases/{DATABASE_ID}"
    r = requests.get(url, headers=headers)
    data = r.json()
    log(f"GET /databases/{{id}} → HTTP {r.status_code}")
    if r.status_code != 200 or data.get("object") == "error":
        log(f"ERROR: {data.get('message', data)}")
        return False
    names = list(data.get("properties", {}).keys())
    log(f"DB 속성 ({len(names)}개): {names}")
    return True


def read_title_plain(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "title":
        # 속성명이 다른 DB에서도 동작하도록 title 타입 속성 자동 탐색
        for val in props.values():
            if val.get("type") == "title":
                p = val
                break
        else:
            return None
    inner = p.get("title", [])
    try:
        return "".join(t.get("plain_text", "") for t in inner) or None
    except (IndexError, KeyError, TypeError):
        return None


def read_number(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "number":
        return None
    return p.get("number")


def sort_pages_for_sync(pages):
    """「순서」(Number) 값이 있는 페이지를 그 값 순으로 앞에 두고, 나머지는 created_time 순.

    Notion 화면에서 끌어 정한 순서는 API 로 읽을 수 없고 created_time 은 분 단위라,
    한꺼번에 옮긴 페이지는 created_time 만으로는 순서가 임의가 된다.
    """
    def key(page):
        order = read_number(page.get("properties", {}), NOTION_PROPERTY_ORDER)
        return (order is None, order if order is not None else 0, page.get("created_time", ""))
    return sorted(pages, key=key)


def read_date_start(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "date":
        return None
    inner = p.get("date")
    if not inner:
        return None
    start = inner.get("start", "")
    return start[:10] if len(start) >= 10 else None


def read_relation(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "relation":
        return []
    return [item["id"] for item in p.get("relation", [])]


def read_multi_select(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "multi_select":
        return []
    return [item["name"] for item in p.get("multi_select", [])]


def read_people(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "people":
        return []
    return [person.get("name", "") for person in p.get("people", []) if person.get("name")]


def read_rich_text_plain(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "rich_text":
        return None
    return "".join(t["plain_text"] for t in p.get("rich_text", [])) or None


def read_files_url(props, prop_name):
    p = props.get(prop_name, {})
    if p.get("type") != "files":
        return None
    files = p.get("files", [])
    if not files:
        return None
    f = files[0]
    if f.get("type") == "external":
        return f.get("external", {}).get("url")
    if f.get("type") == "file":
        return f.get("file", {}).get("url")
    return None


def read_created_time_prop(props, name):
    """Notion created_time 타입 속성 → YYYY-MM-DD"""
    p = props.get(name, {})
    if p.get("type") == "created_time":
        val = p.get("created_time", "")
        return val[:10] if val else None
    return None


def read_last_edited_time_prop(props, name):
    """Notion last_edited_time 타입 속성 → YYYY-MM-DD"""
    p = props.get(name, {})
    if p.get("type") == "last_edited_time":
        val = p.get("last_edited_time", "")
        return val[:10] if val else None
    return None


def blog_sort_date(date_str, title, order=0, slug=None):
    """블로그 정렬용 date 문자열 생성.

    실제 날짜(일)는 그대로 두고 하루 안의 시각으로 순서를 인코딩한다(정오 기준).
    slug 가 숫자면 그 번호를 분 자리에 넣어 주소 번호 순으로 정렬한다.
    slug 가 숫자가 아니면 제목 접두번호(예: "12_...")를 분, Notion 생성 순서(order)를
    초 자리에 넣는다.
    sortPosts:'ascending' 과 함께 동작한다.
    정오 기준이라 타임존에 따른 표시 날짜(일) 이동이 없다.
    """
    if slug is not None and str(slug).isdigit():
        hh, mm = divmod(720 + min(int(slug), 719), 60)  # 720분 = 12:00
        return f"{date_str}T{hh:02d}:{mm:02d}:00"
    m = re.match(r"\s*0*(\d{1,2})_", title or "")
    prefix = int(m.group(1)) if m else 0
    hh, mm = divmod(720 + prefix, 60)
    ss = min(max(int(order or 0), 0), 59)
    return f"{date_str}T{hh:02d}:{mm:02d}:{ss:02d}"


def generate_category_json(dir_path, label, position):
    slug = os.path.basename(dir_path)
    parent = os.path.basename(os.path.dirname(dir_path))
    # generated-index + slug: /docs/{section}/{slug} URL 생성 (category/ 경로 방지)
    data = {"label": label, "position": position,
            "link": {"type": "generated-index", "slug": f"/{parent}/{slug}"}}
    os.makedirs(dir_path, exist_ok=True)
    with open(f"{dir_path}/_category_.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"_category_.json 생성: {dir_path}/_category_.json")


def get_page_blocks(page_id):
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    blocks = []
    params = {}
    while True:
        data = requests.get(url, headers=headers, params=params).json()
        results = data.get("results", [])
        for block in results:
            if block.get("has_children"):
                block["_children"] = get_page_blocks(block["id"])
        blocks.extend(results)
        if not data.get("has_more"):
            break
        params = {"start_cursor": data["next_cursor"]}
    return blocks


def _is_punct(ch):
    return unicodedata.category(ch)[0] in "PS"


def _marker_unsafe(inner, outer):
    """CommonMark 강조 마커 안쪽이 문장부호이고 바깥이 글자면 마커가 열리거나 닫히지 않는다."""
    return bool(outer) and _is_punct(inner) and not outer.isspace() and not _is_punct(outer)


def extract_text_from_rich_text(rich_text_list):
    plains = []
    for text in rich_text_list:
        plain = text["plain_text"]
        while (unescaped := _html.unescape(plain)) != plain:  # 이중 인코딩(&amp;gt; 등) 완전 복원
            plain = unescaped
        plains.append(plain)

    parts = []
    for i, (text, plain) in enumerate(zip(rich_text_list, plains)):
        ann = text.get("annotations", {})
        href = text.get("href")

        if ann.get("code"):
            formatted = f"`{plain}`" if plain.strip() else plain
        else:
            formatted = plain
            if plain.strip():
                # 선행/후행 공백은 마커 밖으로 — '** text **' 방지
                leading = plain[:len(plain) - len(plain.lstrip())]
                trailing = plain[len(plain.rstrip()):]
                core = plain.strip()
                before = "" if leading or href else "".join(plains[:i])[-1:]
                after = "" if trailing or href else "".join(plains[i + 1:])[:1]
                use_html = _marker_unsafe(core[0], before) or _marker_unsafe(core[-1], after)
                if ann.get("bold") or ann.get("italic"):
                    core = core.replace("*", r"\*")  # 강조 마커와 붙으면 '*****' 처럼 글자로 보인다
                for key, marker, tag in (("italic", "*", "em"), ("bold", "**", "strong"),
                                         ("strikethrough", "~~", "del")):
                    if ann.get(key):
                        core = f"<{tag}>{core}</{tag}>" if use_html else f"{marker}{core}{marker}"
                formatted = leading + core + trailing

        parts.append(f"[{formatted}]({_resolve_notion_href(href)})" if href else formatted)

    result = ""
    for part in parts:
        # 마커끼리 붙으면('**가***나*') 서로 섞인다
        if result and part and result[-1] in "`*~" and part[0] in "`*~":
            result += " "
        result += part
    return result


def download_image(url: str, slug: str, index: int) -> str:
    save_dir = f"{STATIC_IMG_DIR}/{slug}"
    os.makedirs(save_dir, exist_ok=True)
    parsed = urlparse(url)
    ext = os.path.splitext(parsed.path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"):
        ext = ".jpg"
    filename = f"img-{index:02d}{ext}"
    filepath = f"{save_dir}/{filename}"
    # Notion 이미지 URL은 매번 바뀌므로(서명 URL) 파일명 존재만으로 캐시하면
    # 교체된 이미지가 반영되지 않는다. 항상 내려받아 내용이 다를 때만 덮어쓴다.
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    new_content = r.content
    if os.path.exists(filepath):
        with open(filepath, "rb") as f:
            if f.read() == new_content:
                log(f"이미지 변경 없음: {filepath}")
                return f"/img/{_last_seg}/{slug}/{filename}"
    with open(filepath, "wb") as f:
        f.write(new_content)
    log(f"이미지 저장: {filepath}")
    return f"/img/{_last_seg}/{slug}/{filename}"


def safe_attachment_name(name: str) -> str:
    """URL·파일시스템에 안전한 파일명. 한글·영숫자·`._-` 만 남기고 공백은 `-` 로."""
    stem, ext = os.path.splitext(name)
    stem = re.sub(r"\s+", "-", stem.strip())
    stem = re.sub(r"[^\w.-]", "", stem)
    stem = re.sub(r"-{2,}", "-", stem).strip("-.")
    ext = re.sub(r"[^\w.]", "", ext)
    return f"{stem or 'file'}{ext}"


def format_file_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


_attachments_written = set()  # blocks_to_markdown 한 번(=한 페이지)에서 쓴 첨부 경로


def prune_attachments(slug: str) -> None:
    """이번 변환에서 쓰지 않은 첨부를 지운다 (Notion 에서 첨부를 뺀 경우). 비면 디렉토리도 지운다."""
    save_dir = f"{STATIC_FILE_DIR}/{slug}"
    if not os.path.isdir(save_dir):
        return
    for fname in os.listdir(save_dir):
        fpath = f"{save_dir}/{fname}"
        if os.path.isfile(fpath) and fpath not in _attachments_written:
            os.remove(fpath)
            log(f"첨부 삭제: {fpath}")
    if not os.listdir(save_dir):
        os.rmdir(save_dir)


def download_attachment(url: str, slug: str, name: str):
    """첨부 파일을 static/files 로 받는다. 이미지와 같이 서명 URL 이라 매번 받고 내용이 다를 때만 쓴다.
    반환: (사이트 경로, 바이트 수)"""
    save_dir = f"{STATIC_FILE_DIR}/{slug}"
    os.makedirs(save_dir, exist_ok=True)
    filename = safe_attachment_name(name)
    filepath = f"{save_dir}/{filename}"
    _attachments_written.add(filepath)
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    new_content = r.content
    unchanged = False
    if os.path.exists(filepath):
        with open(filepath, "rb") as f:
            unchanged = f.read() == new_content
    if unchanged:
        log(f"첨부 변경 없음: {filepath}")
    else:
        with open(filepath, "wb") as f:
            f.write(new_content)
        log(f"첨부 저장: {filepath}")
    return f"/files/{os.path.basename(STATIC_FILE_DIR.rstrip('/'))}/{slug}/{filename}", len(new_content)


def render_file_card(name: str, href: str = "", size_label: str = "") -> str:
    """Notion 첨부 블록처럼 '확장자 · 파일명 · 크기' 한 줄 카드. href 가 없으면 링크 없이 이름만."""
    ext = os.path.splitext(name)[1].lstrip(".").upper() or "FILE"
    inner = (f'<span class="notion-file__ext">{_html.escape(ext)}</span>'
             f'<span class="notion-file__name">{_html.escape(name)}</span>')
    if size_label:
        inner += f'<span class="notion-file__size">{size_label}</span>'
    if href:
        # href 를 ASCII 로 인코딩한다 — 꺾쇠 안에 한글이 있으면 escape_mdx_angle_brackets 가 태그를 글자로 바꾼다
        href = quote(href, safe=":/?#[]@!$&'()*+,;=%~")
        inner = (f'<a class="notion-file__link" href="{_html.escape(href, quote=True)}" '
                 f'target="_blank" rel="noopener noreferrer">{inner}</a>')
        return f'<div class="notion-file">{inner}</div>\n\n'
    return f'<div class="notion-file notion-file--missing">{inner}</div>\n\n'


def indent_md(text, prefix="  "):
    lines = text.rstrip("\n").splitlines()
    return "\n".join(prefix + line if line.strip() else line for line in lines) + "\n"


def _gfm_cell(text):
    """GFM 셀은 한 줄이어야 하므로 줄바꿈을 <br> 로 바꾼다. 코드 스팬 안에서는 <br> 이 글자로 보여 공백으로 둔다."""
    text = re.sub(r"`[^`]+`", lambda m: m.group(0).replace("\n", " "), text.strip())
    return re.sub(r"[ \t]*\n[ \t]*", "<br>", text)


def block_to_markdown(block, slug, image_counter, item_num=1):
    b_type = block["type"]
    children = block.get("_children", [])

    def render_children():
        return "".join(block_to_markdown(c, slug, image_counter) for c in children)

    def render_children_hoist_images():
        # 리스트 항목의 직속 이미지 자식은 들여쓰기하면 좁게 렌더되므로
        # 최상위(전체 폭) 블록으로 분리한다. 문서 순서대로 렌더해 카운터 일관성 유지.
        nested, hoisted = [], []
        for c in children:
            rendered = block_to_markdown(c, slug, image_counter)
            (hoisted if c["type"] == "image" else nested).append(rendered)
        return "".join(nested), "".join(hoisted)

    if b_type == "table":
        if not children:
            return ""
        tbl = block.get("table", {})
        col_header = tbl.get("has_column_header", False)  # 1행 헤더
        row_header = tbl.get("has_row_header", False)     # 1열 헤더
        has_color = any(
            _get_cell_bg(cell)
            for row in children
            for cell in row.get("table_row", {}).get("cells", [])
        )
        has_pipe = any(
            "|" in extract_text_from_rich_text(cell)
            for row in children
            for cell in row.get("table_row", {}).get("cells", [])
        )
        if has_color or row_header or has_pipe:
            lines = ["<table>"]
            in_tbody = False
            for i, row in enumerate(children):
                cells = row.get("table_row", {}).get("cells", [])
                is_col_header_row = col_header and i == 0
                if is_col_header_row:
                    lines.append("<thead><tr>")
                else:
                    if not in_tbody:
                        lines.append("<tbody>")
                        in_tbody = True
                    lines.append("<tr>")
                for j, cell in enumerate(cells):
                    is_th = is_col_header_row or (row_header and j == 0)
                    tag = "th" if is_th else "td"
                    bg = _get_cell_bg(cell)
                    text = _rich_text_to_html(cell).strip("\n").replace("\n", "<br>")
                    attr = f' data-notion-bg="{bg}"' if bg else ""
                    lines.append(f"<{tag}{attr}>{text}</{tag}>")
                lines.append("</tr></thead>" if is_col_header_row else "</tr>")
            lines.append("</tbody></table>")
            return "\n".join(lines) + "\n\n"
        lines = []
        for i, row in enumerate(children):
            cells = row.get("table_row", {}).get("cells", [])
            row_text = " | ".join(
                _gfm_cell(extract_text_from_rich_text(cell))
                for cell in cells
            )
            lines.append(f"| {row_text} |")
            if i == 0:  # GFM 테이블은 구분선 필수 — col_header 여부 무관
                sep = " | ".join("---" for _ in cells)
                lines.append(f"| {sep} |")
        return "\n".join(lines) + "\n\n"

    elif b_type in ("column_list", "column"):
        return render_children()

    elif b_type in (
        "paragraph", "heading_1", "heading_2", "heading_3", "heading_4",
        "bulleted_list_item", "numbered_list_item", "to_do",
        "toggle", "quote", "callout",
    ):  # callout은 아래 elif에서 별도 처리 — 이 tuple 포함은 rich_text 추출용
        rich_text = block[b_type].get("rich_text", [])
        content = extract_text_from_rich_text(rich_text)
        # 리스트 항목은 render_children_hoist_images()로 별도 렌더 — 여기서 렌더하면
        # 이미지가 이중 렌더되고 image_counter가 두 번 증가한다.
        child_md = "" if b_type in ("bulleted_list_item", "numbered_list_item") else render_children()
        if b_type == "paragraph":
            # 단일 멀티라인 인라인 코드 (`...\n...`) → fenced code block
            # CommonMark 파서가 인라인 코드 내 \n을 공백으로 치환하므로 선변환 필요
            _m = re.match(r'^`([^`]+)`$', content)
            if _m and '\n' in _m.group(1):
                return f"```\n{_m.group(1)}\n```\n\n" + child_md
            # Shift+Enter → CommonMark hard line break (스페이스 2개 + \n)
            if '\n' in content:
                content = content.replace('\n', '  \n')
            return (content + "\n\n" if content else "\n") + child_md
        elif b_type == "heading_1":
            return f"## {content}\n\n" + child_md
        elif b_type == "heading_2":
            return f"### {content}\n\n" + child_md
        elif b_type == "heading_3":
            return f"#### {content}\n\n" + child_md
        elif b_type == "heading_4":
            return f"##### {content}\n\n" + child_md
        elif b_type == "bulleted_list_item":
            # "2. 내용" 같이 숫자+점으로 시작하면 GFM이 nested ordered list로 파싱 — 이스케이프
            safe = re.sub(r'^(\d+)\. ', r'\1\\. ', content)
            nested, hoisted = render_children_hoist_images()
            # 빈 불릿 '- ' 은 윗줄 텍스트 바로 밑에 오면 setext 제목 밑줄로 읽혀 윗줄이 h2 가 된다
            if not safe.strip():
                if not nested:
                    return hoisted
                safe = "&nbsp;"
            safe = safe.replace("\n", "  \n  ")
            item = f"- {safe}\n{indent_md(nested)}\n" if nested else f"- {safe}\n\n"
            return item + hoisted
        elif b_type == "numbered_list_item":
            nested, hoisted = render_children_hoist_images()
            content = content.replace("\n", "  \n   ")
            item = f"{item_num}. {content}\n{indent_md(nested, '   ')}\n" if nested else f"{item_num}. {content}\n\n"
            return item + hoisted
        elif b_type == "to_do":
            checked = "[x]" if block["to_do"]["checked"] else "[ ]"
            content = content.replace("\n", "  \n  ")
            return f"- {checked} {content}\n\n" + child_md
        elif b_type == "quote":
            content = content.replace("\n", "  \n> ")
            if child_md:
                child_quoted = "\n".join(
                    f"> {line}" if line.strip() else ">"
                    for line in child_md.rstrip("\n").splitlines()
                )
                return f"> {content}\n>\n{child_quoted}\n\n"
            return f"> {content}\n\n"
        elif b_type == "callout":
            callout_data = block.get("callout", {})
            color = callout_data.get("color", "default")
            admonition = _color_to_admonition(color)
            icon_data = callout_data.get("icon", {})
            emoji = icon_data.get("emoji", "")
            prefix = f"{emoji} " if emoji else ""
            inner = f"{prefix}{content}".replace("\n", "  \n")
            if child_md:
                if emoji and not content:
                    inner = f'<div class="notion-callout-icon">{emoji}</div>'
                inner += "\n\n" + child_md.rstrip("\n")
            return f":::{admonition}\n{inner}\n:::\n\n"
        elif b_type == "toggle":
            if child_md:
                # <summary> 안에서는 마크다운이 처리되지 않으므로 HTML 태그로 변환
                summary = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
                summary = re.sub(r'\*(.+?)\*', r'<em>\1</em>', summary)
                summary = re.sub(r'`(.+?)`', r'<code>\1</code>', summary)
                return f"<details>\n<summary>{summary}</summary>\n\n{child_md}\n</details>\n\n"
            return f"- {content}\n"

    elif b_type == "table_row":
        return ""  # table 블록 내부에서만 처리

    elif b_type == "code":
        raw_lang = block["code"].get("language", "text")
        language = _NOTION_LANG_MAP.get(raw_lang.lower(), raw_lang)
        raw = extract_text_from_rich_text(block["code"].get("rich_text", []))
        content = _html.unescape(raw)  # Notion이 &lt; &gt; 등을 반환할 때 코드 블록 내 이중 이스케이프 방지
        return f"```{language}\n{content}\n```\n\n"

    elif b_type == "image":
        url = (
            block["image"].get("file", {}).get("url")
            or block["image"].get("external", {}).get("url")
            or ""
        )
        if not url:
            return ""
        try:
            local_path = download_image(url, slug, image_counter[0])
            image_counter[0] += 1
            return f"![image]({local_path})\n\n"
        except Exception as e:
            log(f"WARN: 이미지 다운로드 실패 ({url[:60]}...): {e}")
            return f"![image]({url})\n\n"

    elif b_type in ("file", "pdf"):
        data = block.get(b_type, {})
        kind = data.get("type")
        url = (data.get(kind) or {}).get("url", "") if kind else ""
        name = (data.get("name") or "").strip() or unquote(os.path.basename(urlparse(url).path)) or "첨부 파일"
        if not url:
            return render_file_card(name)
        if kind == "external":
            return render_file_card(name, url)
        try:
            href, size = download_attachment(url, slug, name)
            return render_file_card(name, href, format_file_size(size))
        except Exception as e:
            log(f"WARN: 첨부 다운로드 실패 ({name}): {e}")
            return render_file_card(name)

    elif b_type == "divider":
        return "---\n\n"

    elif b_type == "child_page":
        title = block.get("child_page", {}).get("title", "")
        page_id = block.get("id", "").replace("-", "")
        if not title or not page_id:
            return ""
        return f"- [{title}](https://www.notion.so/{page_id})\n\n"

    elif b_type == "link_to_page":
        link_data = block.get("link_to_page", {})
        page_id = (link_data.get("page_id") or link_data.get("database_id") or "").replace("-", "")
        if not page_id:
            return ""
        return f"- [페이지 링크](https://www.notion.so/{page_id})\n\n"

    elif b_type == "bookmark":
        url = block.get("bookmark", {}).get("url", "")
        if not url:
            return ""
        caption_parts = block.get("bookmark", {}).get("caption", [])
        caption = extract_text_from_rich_text(caption_parts) if caption_parts else ""
        label = caption if caption else url
        return f"[{label}]({url})\n\n"

    elif b_type == "link_preview":
        url = block.get("link_preview", {}).get("url", "")
        if not url:
            return ""
        return f"[{url}]({url})\n\n"

    return ""


_HTML_TAGS = set("""a abbr b blockquote br caption code col colgroup dd del details div dl dt em figcaption figure
h1 h2 h3 h4 h5 h6 hr i img ins kbd li mark ol p pre s small span strong sub summary sup table tbody td tfoot th
thead tr u ul""".split())


def escape_mdx_angle_brackets(text):
    """<한글> 같이 비 ASCII를 포함한 꺾쇠 패턴을 MDX가 태그로 해석하지 않도록 이스케이프.
    코드 블록(```...```) 및 인라인 코드(`...`) 내부는 건너뜀."""
    parts = re.split(r'(```[\s\S]*?```|`[^`\n]+`)', text)
    result = []
    for i, part in enumerate(parts):
        if i % 2 == 1:  # 코드 스팬/블록 — 그대로 유지
            result.append(part)
        else:
            part = re.sub(r'<([^>\n]*[^\x00-\x7F\n][^>\n]*)>', r'&lt;\1&gt;', part)
            # <host>:<port> 같은 영문 자리표시도 태그로 해석돼 화면에서 사라진다
            part = re.sub(
                r'<(/?)([A-Za-z][\w-]*)>',
                lambda m: m.group(0) if m.group(2).lower() in _HTML_TAGS else f'&lt;{m.group(1)}{m.group(2)}&gt;',
                part,
            )
            result.append(part)
    return ''.join(result)


def escape_single_tildes(text):
    """단독 ~ 를 \~ 로 이스케이프. 백틱 인라인 코드·코드 블록 내부는 제외.
    코드 스팬 안에서 \~ 는 리터럴로 렌더링되므로 이스케이프하면 안 된다.
    HTML 표 안도 마크다운으로 해석되지 않아 백슬래시가 그대로 보인다."""
    parts = re.split(r'(```[\s\S]*?```|`[^`\n]+`|<table>[\s\S]*?</table>)', text)
    result = []
    for i, part in enumerate(parts):
        if i % 2 == 1:  # 백틱 코드 스팬/블록 — 그대로 유지
            result.append(part)
        else:
            result.append(re.sub(r'(?<!~)~(?!~)', r'\\~', part))
    return ''.join(result)


_OL_RESET_TYPES = {
    "heading_1", "heading_2", "heading_3", "heading_4",
    # bulleted_list_item / to_do 는 번호 목록 항목 사이에 주석·sub-bullet로 나타나므로 리셋 안 함
    "table", "toggle", "column_list",
}


def blocks_to_markdown(blocks, slug):
    _attachments_written.clear()
    image_counter = [0]
    ol_seq = [0]  # numbered_list_item 연속 카운터

    def convert(b):
        btype = b.get("type", "")
        if btype == "numbered_list_item":
            ol_seq[0] += 1
        elif btype in _OL_RESET_TYPES:
            ol_seq[0] = 0
        # code / paragraph / image / divider / quote / callout 은 리셋 안 함 (split-OL 연속 번호 유지)
        return block_to_markdown(b, slug, image_counter, ol_seq[0])

    body = "".join(convert(b) for b in blocks)
    prune_attachments(slug)
    body = escape_mdx_angle_brackets(body)
    body = re.sub(r'(<[a-zA-Z][^>]*/)\s*&gt;', r'\1>', body)
    body = escape_single_tildes(body)
    # 연속된 리스트 항목 사이의 빈 줄 제거 (loose → tight list)
    prev = None
    while prev != body:
        prev = body
        body = re.sub(
            r'(^(?:- (?:\[[ x]\] )?|\d+\. )[^\n]+)\n\n(?=(?:- (?:\[[ x]\] )?|\d+\. ))',
            r'\1\n',
            body,
            flags=re.MULTILINE,
        )
    return body


def slugify(title):
    slug = re.sub(r"[^\w\s-]", "", title.lower())
    slug = re.sub(r"[\s_]+", "-", slug).strip("-")
    return slug or "page"


def load_sync_map():
    if not os.path.exists(SYNC_MAP_FILE):
        return {}
    with open(SYNC_MAP_FILE, encoding="utf-8") as f:
        raw = json.load(f)
    # 구 포맷 {id: "filepath"} → 신 포맷 {id: {"file": ..., "last_edited": ...}} 자동 변환
    result = {}
    for pid, val in raw.items():
        if isinstance(val, str):
            result[pid] = {"file": val, "last_edited": ""}
        else:
            result[pid] = val
    return result


def save_sync_map(mapping):
    os.makedirs(SAVE_DIR, exist_ok=True)
    with open(SYNC_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)


def _insert_truncate_marker(body):
    """블로그 excerpt 경계용 <!--truncate--> 삽입.

    선행 제목(#...)은 excerpt에 남기고, 첫 실제 콘텐츠 블록이 끝나는 지점 뒤에
    마커를 넣는다. 콘텐츠 블록이 없으면(제목/빈 줄만) 원본을 그대로 반환한다.
    section-break 구분선을 excerpt 경계로 오인하지 않는다.
    """
    if "<!--truncate-->" in body:
        return body
    lines = body.split("\n")

    def _skippable(line):
        stripped = line.strip()
        # 빈 줄·제목·구분선은 excerpt의 첫 콘텐츠로 취급하지 않는다
        return stripped == "" or bool(re.match(r"#{1,6}\s", line)) or re.fullmatch(r"-{3,}", stripped)

    i = 0
    while i < len(lines) and _skippable(lines[i]):
        i += 1
    if i >= len(lines):
        return body
    j = i
    while j < len(lines) and lines[j].strip() != "":
        j += 1
    head = "\n".join(lines[:j])
    tail = "\n".join(lines[j:]).lstrip("\n")
    return head + "\n\n<!--truncate-->\n\n" + tail


def save_doc_page(page, position, existing_map, parent_slug=None, is_parent=False):
    """Notion 페이지를 Markdown 파일로 저장한다.

    - is_parent=True: 하위 항목을 가진 루트 페이지 →
        {SAVE_DIR}/{slug}/index.md 저장 + _category_.json 생성
    - parent_slug 있음: 자식 페이지 →
        {SAVE_DIR}/{parent_slug}/{slug}.md 저장
    - 둘 다 없음: 기존 동작 (루트 레벨 평면 저장)
    """
    page_id = page["id"]
    last_edited = page.get("last_edited_time", "")
    created_time = page.get("created_time", "")
    props = page.get("properties", {})
    title = read_title_plain(props, NOTION_PROPERTY_TITLE) or "제목없음"
    order = position

    slug = slugify(title)

    if BLOG_MODE:
        date_str = (read_created_time_prop(props, NOTION_PROPERTY_BLOG_CREATED)
                    or (created_time[:10] if created_time else "1970-01-01"))
        new_filename = f"{SAVE_DIR}/{date_str}-{slug}.md"
        url_slug = None  # blog 플러그인이 파일명에서 자동 결정
    elif is_parent:
        new_filename = f"{SAVE_DIR}/{slug}/index.md"
        url_slug = slug  # "/"는 절대경로(/docs/)로 해석됨 → 디렉토리명 사용
    elif parent_slug:
        new_filename = f"{SAVE_DIR}/{parent_slug}/{slug}.md"
        url_slug = str(order)
    else:
        new_filename = f"{SAVE_DIR}/{slug}.md"
        url_slug = str(order)

    existing_entry = existing_map.get(page_id)
    if isinstance(existing_entry, dict):
        old_filename = existing_entry.get("file")
        stored_last_edited = existing_entry.get("last_edited", "")
        stored_hash = existing_entry.get("content_hash", "")
        stored_order = existing_entry.get("order")
        stored_parent = existing_entry.get("parent_id")
    elif isinstance(existing_entry, str):
        old_filename = existing_entry
        stored_last_edited = ""
        stored_hash = ""
        stored_order = None
        stored_parent = None
    else:
        old_filename = None
        stored_last_edited = ""
        stored_hash = ""
        stored_order = None
        stored_parent = None

    current_parent_id = parent_slug  # 문자열 slug or None

    order_unchanged = BLOG_MODE or stored_order == order
    if (last_edited and stored_last_edited == last_edited
            and old_filename == new_filename
            and os.path.exists(new_filename)
            and order_unchanged
            and stored_parent == current_parent_id):
        log(f"변경 없음, 스킵: {title}")
        if not BLOG_MODE and is_parent:
            # _category_.json이 없으면 재생성
            cat_path = f"{SAVE_DIR}/{slug}/_category_.json"
            if not os.path.exists(cat_path):
                generate_category_json(f"{SAVE_DIR}/{slug}", title, order)
            # 빈 body index.md 삭제 (skip 경로에서도 정리)
            _m = re.match(r'^---\n.*?\n---\n*$', open(new_filename, encoding='utf-8').read().strip(), re.DOTALL)
            if _m:
                os.remove(new_filename)
                log(f"빈 부모 index.md 삭제 (스킵): {new_filename}")
        return title, new_filename, last_edited, stored_hash, order

    if old_filename and old_filename != new_filename:
        for candidate in [old_filename, old_filename.replace(".md", ".mdx")]:
            if os.path.exists(candidate):
                os.remove(candidate)
                log(f"이름 변경으로 기존 파일 삭제: {candidate}")

    blocks = get_page_blocks(page_id)
    body = blocks_to_markdown(blocks, slug)
    content_hash = hashlib.sha256(body.encode()).hexdigest()

    safe_title = title.replace('"', '\\"')

    if BLOG_MODE:
        # truncate 마커 삽입: 선행 제목은 excerpt에 남기고 첫 콘텐츠 블록 뒤에 삽입
        body = _insert_truncate_marker(body)

        authors_list = read_multi_select(props, NOTION_PROPERTY_AUTHORS)
        if not authors_list:
            authors_list = read_people(props, NOTION_PROPERTY_AUTHORS)
        description = read_rich_text_plain(props, NOTION_PROPERTY_DESCRIPTION)
        tags = read_multi_select(props, NOTION_PROPERTY_TAGS)
        last_edited_date = read_last_edited_time_prop(props, NOTION_PROPERTY_BLOG_LAST_EDITED)
        raw_slug = read_rich_text_plain(props, NOTION_PROPERTY_SLUG)
        safe_slug = re.sub(r"[^a-z0-9-]", "", raw_slug.lower().replace(" ", "-")) if raw_slug else None

        # Notion에 slug 속성이 없으면 기존 파일에 설정된 slug 보존
        if not safe_slug and os.path.exists(new_filename):
            with open(new_filename, encoding="utf-8") as _f:
                _existing_slug_m = re.search(r"^slug:\s*(\S+)", _f.read(), re.MULTILINE)
            if _existing_slug_m:
                safe_slug = _existing_slug_m.group(1)

        # Notion slug도 없고 기존 파일 slug도 없으면 순서 번호를 기본값으로 사용
        if not safe_slug:
            safe_slug = str(order)

        lines = ["---", f'title: "{safe_title}"', f"date: {blog_sort_date(date_str, title, order, safe_slug)}"]
        if safe_slug:
            lines.append(f"slug: {safe_slug}")
        if authors_list:
            lines.append(f"authors: [{', '.join(authors_list)}]")
        if description:
            safe_desc = description.replace('"', '\\"')
            lines.append(f'description: "{safe_desc}"')
        if tags:
            lines.append(f"tags: [{', '.join(tags)}]")
        if last_edited_date and last_edited_date != date_str:
            lines.append(f"last_update:")
            lines.append(f"  date: {last_edited_date}")
        lines.append("---\n")
        frontmatter = "\n".join(lines) + "\n"
    # 부모 index.md는 id를 생략 → Docusaurus가 파일경로 기반으로 ID 부여 (section/slug/index)
    # 자식·평면 페이지는 id를 명시 (section 내 고유 식별자)
    elif is_parent:
        _desc = read_rich_text_plain(props, NOTION_PROPERTY_DESCRIPTION)
        _tags = read_multi_select(props, NOTION_PROPERTY_TAGS)
        _kw   = read_rich_text_plain(props, NOTION_PROPERTY_KEYWORDS)
        _last_edit = read_last_edited_time_prop(props, NOTION_PROPERTY_DOCS_LAST_EDITED)
        _lines = ["---", f'title: "{safe_title}"', f"sidebar_position: {order}", f'slug: "{url_slug}"']
        if _desc:
            _lines.append(f'description: "{_desc.replace(chr(34), chr(92)+chr(34))}"')
        if _tags:
            _lines.append(f"tags: [{', '.join(_tags)}]")
        # keywords: Notion keywords 속성 우선, 없으면 tags에서 파생
        # '-'만 있는 항목은 Notion 빈값 표시자 — YAML 파싱 오류 방지를 위해 필터링
        _kw_list = [k.strip() for k in _kw.split(",") if k.strip() and k.strip() != '-'] if _kw else _tags
        if _kw_list:
            _lines.append(f"keywords: [{', '.join(_kw_list)}]")
        if _last_edit:
            _lines.extend(["last_update:", f"  date: {_last_edit}"])
        _lines.append("---\n")
        frontmatter = "\n".join(_lines) + "\n"
    else:
        _desc = read_rich_text_plain(props, NOTION_PROPERTY_DESCRIPTION)
        _tags = read_multi_select(props, NOTION_PROPERTY_TAGS)
        _kw   = read_rich_text_plain(props, NOTION_PROPERTY_KEYWORDS)
        _last_edit = read_last_edited_time_prop(props, NOTION_PROPERTY_DOCS_LAST_EDITED)
        _lines = ["---", f"id: {slug}", f'title: "{safe_title}"', f"sidebar_position: {order}", f'slug: "{url_slug}"']
        if _desc:
            _lines.append(f'description: "{_desc.replace(chr(34), chr(92)+chr(34))}"')
        if _tags:
            _lines.append(f"tags: [{', '.join(_tags)}]")
        # keywords: Notion keywords 속성 우선, 없으면 tags에서 파생
        # '-'만 있는 항목은 Notion 빈값 표시자 — YAML 파싱 오류 방지를 위해 필터링
        _kw_list = [k.strip() for k in _kw.split(",") if k.strip() and k.strip() != '-'] if _kw else _tags
        if _kw_list:
            _lines.append(f"keywords: [{', '.join(_kw_list)}]")
        if _last_edit:
            _lines.extend(["last_update:", f"  date: {_last_edit}"])
        _lines.append("---\n")
        frontmatter = "\n".join(_lines) + "\n"

    if is_parent:
        generate_category_json(f"{SAVE_DIR}/{slug}", title, order)
        if not body.strip():
            # body 없음 → index.md 불필요, 기존 파일 있으면 삭제
            if os.path.exists(new_filename):
                os.remove(new_filename)
                log(f"빈 부모 index.md 삭제: {new_filename}")
            return title, new_filename, last_edited, content_hash, order

    os.makedirs(os.path.dirname(new_filename) if os.path.dirname(new_filename) else SAVE_DIR, exist_ok=True)
    with open(new_filename, "w", encoding="utf-8") as f:
        f.write(frontmatter + body)

    return title, new_filename, last_edited, content_hash, order


def remove_orphans(synced_files, previously_tracked):
    """이전 sync에서 Notion이 만든 파일 중 이번에 사라진 것만 삭제.
    수동 작성 파일(sync map에 없던 파일)은 건드리지 않는다.
    계층 구조로 생성된 서브디렉토리도 정리한다."""
    import shutil
    if not os.path.isdir(SAVE_DIR):
        return
    section = SAVE_DIR.rstrip("/").split("/")[-1]

    # 루트 레벨 평면 파일 정리
    for fname in os.listdir(SAVE_DIR):
        if fname in SKIP_FILES or fname.startswith("."):
            continue
        if not (fname.endswith(".md") or fname.endswith(".mdx")):
            continue
        fpath = os.path.join(SAVE_DIR, fname)
        if fpath in previously_tracked and fpath not in synced_files:
            os.remove(fpath)
            log(f"미추적 파일 삭제: {fpath}")
            slug = os.path.splitext(fname)[0]
            for asset_dir in (f"static/img/{section}/{slug}", f"static/files/{section}/{slug}"):
                if os.path.isdir(asset_dir):
                    shutil.rmtree(asset_dir)
                    log(f"연관 이미지·첨부 삭제: {asset_dir}")

    # 서브디렉토리(부모 페이지 디렉토리) 정리
    for dname in os.listdir(SAVE_DIR):
        if dname.startswith("."):
            continue
        dpath = os.path.join(SAVE_DIR, dname)
        if not os.path.isdir(dpath):
            continue
        # 이 디렉토리가 sync가 만든 것인지 확인: index.md가 previously_tracked에 있었던 경우
        index_path = os.path.join(dpath, "index.md")
        if index_path not in previously_tracked:
            continue  # sync가 만들지 않은 디렉토리는 건드리지 않음
        # 디렉토리 내부의 개별 orphan 파일 정리 (자식 페이지 하나만 Notion에서 삭제된 경우)
        for fname in os.listdir(dpath):
            if fname in SKIP_FILES or fname.startswith("."):
                continue
            if not (fname.endswith(".md") or fname.endswith(".mdx")):
                continue
            fpath = os.path.join(dpath, fname)
            if fpath in previously_tracked and fpath not in synced_files:
                os.remove(fpath)
                log(f"미추적 파일 삭제: {fpath}")
                slug = os.path.splitext(fname)[0]
                for asset_dir in (f"static/img/{section}/{slug}", f"static/files/{section}/{slug}"):
                    if os.path.isdir(asset_dir):
                        shutil.rmtree(asset_dir)
                        log(f"연관 이미지·첨부 삭제: {asset_dir}")
        # 해당 디렉토리의 모든 파일이 synced_files에서 제거됐는지 확인
        remaining = [f for f in synced_files if f.startswith(dpath + os.sep)]
        if not remaining:
            shutil.rmtree(dpath)
            log(f"빈 부모 디렉토리 삭제: {dpath}")
            for asset_dir in (f"static/img/{section}/{dname}", f"static/files/{section}/{dname}"):
                if os.path.isdir(asset_dir):
                    shutil.rmtree(asset_dir)
                    log(f"연관 이미지·첨부 삭제: {asset_dir}")


def main():
    if not verify_database_access():
        sys.exit(1)

    url = f"https://api.notion.com/v1/databases/{DATABASE_ID}/query"
    payload = {}

    if FETCH_MODE == "DAILY":
        kst = timezone(timedelta(hours=TIMEZONE_HOURS))
        target_date = (datetime.now(kst) - timedelta(days=1)).strftime("%Y-%m-%d")
        log(f"[모드: 일간] {target_date} 조회")
        payload["filter"] = {
            "property": NOTION_PROPERTY_DATE,
            "date": {"equals": target_date},
        }
    else:
        log("[모드: 전체] 모든 페이지 조회")

    existing_map = load_sync_map()
    _build_page_link_map(existing_map)
    log(f"기존 파일 {len(existing_map)}개 추적 중")

    has_more = True
    next_cursor = None
    saved = 0
    synced_files = set()

    # 전체 페이지 수집
    all_pages = []
    while has_more:
        if next_cursor:
            payload["start_cursor"] = next_cursor
        res = requests.post(url, headers=headers, json=payload)
        data = res.json()
        if res.status_code != 200 or data.get("object") == "error":
            log(f"ERROR: {data.get('message', data)}")
            sys.exit(1)

        all_pages.extend(data.get("results", []))
        has_more = data.get("has_more", False)
        next_cursor = data.get("next_cursor")

    # FETCH_MODE=ALL: 「순서」 값 → created_time 오름차순 정렬 후 position 배정
    if FETCH_MODE != "DAILY":
        all_pages = sort_pages_for_sync(all_pages)
        log(f"총 {len(all_pages)}개 페이지, 「{NOTION_PROPERTY_ORDER}」·created_time 오름차순 정렬")

    # 부모-자식 관계 구성
    page_by_id = {p["id"]: p for p in all_pages}
    children_map = {}  # {parent_id: [child_page_id, ...]}
    for page in all_pages:
        child_ids = read_relation(page.get("properties", {}), NOTION_PROPERTY_SUBITEM)
        # DB 내에 존재하는 ID만 유효한 자식으로 인정
        valid_children = [cid for cid in child_ids if cid in page_by_id]
        if valid_children:
            children_map[page["id"]] = valid_children

    child_id_set = {cid for children in children_map.values() for cid in children}
    root_pages = [p for p in all_pages if p["id"] not in child_id_set]

    has_hierarchy = bool(children_map)
    if has_hierarchy:
        log(f"계층 구조 감지: {len(children_map)}개 부모, {len(child_id_set)}개 자식")
    else:
        log("계층 구조 없음, 평면 모드로 동작")

    def process_page(page, position, parent_slug=None, is_parent=False):
        title, filepath, last_edited, content_hash, page_order = save_doc_page(
            page, position, existing_map,
            parent_slug=parent_slug, is_parent=is_parent,
        )
        existing_map[page["id"]] = {
            "file": filepath,
            "last_edited": last_edited,
            "content_hash": content_hash,
            "order": page_order,
            "parent_id": parent_slug,
        }
        synced_files.add(filepath)
        log(f"저장: {filepath} ({title})")
        return title, filepath

    for root_position, page in enumerate(root_pages, start=1):
        page_id = page["id"]
        if page_id in children_map:
            # 부모 페이지
            parent_title, parent_filepath = process_page(
                page, root_position, is_parent=True,
            )
            parent_slug = slugify(read_title_plain(page.get("properties", {}), NOTION_PROPERTY_TITLE) or "제목없음")
            # 자식 페이지들 처리
            child_pages = [
                page_by_id[cid] for cid in children_map[page_id]
                if cid in page_by_id
            ]
            child_pages.sort(key=lambda p: p.get("created_time", ""))
            for child_position, child_page in enumerate(child_pages, start=1):
                process_page(child_page, child_position, parent_slug=parent_slug)
                saved += 1
            saved += 1
        else:
            # 루트 레벨 평면 페이지
            process_page(page, root_position)
            saved += 1

    if FETCH_MODE != "DAILY":
        previously_tracked = {
            (v["file"] if isinstance(v, dict) else v)
            for v in existing_map.values()
        }
        remove_orphans(synced_files, previously_tracked)
        existing_map = {
            k: v for k, v in existing_map.items()
            if (v["file"] if isinstance(v, dict) else v) in synced_files
        }

    save_sync_map(existing_map)
    log(f"완료: {saved}개 저장")

    # docs/* 섹션에서 sync 결과가 0개면 빌드 실패 방지용 placeholder 생성.
    # 실제 문서가 생기면 자동 제거.
    if SAVE_DIR.startswith("docs/") and FETCH_MODE != "DAILY":
        placeholder = os.path.join(SAVE_DIR, "placeholder.md")
        if not synced_files:
            if not os.path.exists(placeholder):
                with open(placeholder, "w", encoding="utf-8") as f:
                    f.write("---\ntitle: \"준비 중\"\nsidebar_position: 1\nslug: \"placeholder\"\n---\n\n콘텐츠를 준비 중입니다.\n")
                log(f"[placeholder] DB 비어 있음 → {placeholder} 생성")
        elif os.path.exists(placeholder):
            os.remove(placeholder)
            log(f"[placeholder] 실제 문서 존재 → {placeholder} 제거")


if __name__ == "__main__":
    main()
