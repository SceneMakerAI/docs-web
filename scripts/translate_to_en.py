"""
translate_to_en.py — docs/ + blog/ 파일을 DeepL로 번역하여 i18n/en/ 에 저장

매주 GitHub Actions (weekly-translate.yml) 에서 실행.
body SHA-256 해시를 .notion-translate-hashes.json 에 캐시해
내용이 동일한 파일은 DeepL 호출 없이 스킵한다.

Env vars:
  DEEPL_API_KEY   DeepL API 키 (Free: :fx 로 끝남, Pro: 일반 키)
"""
import hashlib
import html
import json
import os
import re
import sys
import time
import requests


DEEPL_API_KEY = os.environ.get("DEEPL_API_KEY", "")
HASH_FILE = ".notion-translate-hashes.json"

EN_DOCS_DIR = "i18n/en/docusaurus-plugin-content-docs/current/"
EN_BLOG_DIR = "i18n/en/docusaurus-plugin-content-blog/"
KR_AUTHORS_YML = "blog/authors.yml"
EN_AUTHORS_YML = EN_BLOG_DIR + "authors.yml"

_PROG_LANG_PROTECT = {
    'bash', 'sh', 'shell', 'python', 'py', 'javascript', 'js',
    'typescript', 'ts', 'yaml', 'yml', 'json', 'toml', 'ini',
    'sql', 'css', 'scss', 'html', 'xml', 'java', 'cpp', 'c',
    'csharp', 'go', 'rust', 'ruby', 'php', 'swift', 'kotlin',
    'r', 'diff', 'dockerfile', 'makefile',
    'mermaid',  # 사전 번역 후 이중 번역 방지
}

# 주석이 # 으로 시작하는 언어 (한국어 주석만 번역)
_HASH_COMMENT_LANGS = {'bash', 'sh', 'shell', 'python', 'py', 'r', 'makefile'}
# 주석이 // 로 시작하는 언어
_SLASH_COMMENT_LANGS = {'javascript', 'js', 'typescript', 'ts', 'java', 'cpp', 'c', 'csharp', 'go', 'rust', 'swift', 'kotlin'}

_KO_RE = re.compile(r'[가-힣]')


def log(msg):
    print(f"[translate] {msg}", flush=True)


def _protect_code_blocks(body):
    store = {}

    def replacer(m):
        lang = m.group(1).strip().lower()
        if lang in _PROG_LANG_PROTECT:
            key = f'__CODE{len(store)}__'
            store[key] = m.group(0)
            return key
        return m.group(0)

    protected = re.sub(r'```(\w*)\n[\s\S]*?```', replacer, body)
    return protected, store


def _restore_code_blocks(body, store):
    for key, val in store.items():
        body = body.replace(key, val)
    return body


def _protect_images(body):
    """이미지 마크다운 전체(![alt](/url))를 placeholder 태그로 보호.
    URL만 보호하면 DeepL(tag_handling=html)이 self-closing 태그 뒤 ) 를
    다음 줄로 밀어내 이미지 구문을 깨뜨린다 — 구문 전체를 감춰 괄호를 못 보게 한다."""
    store = {}

    def _sub(m):
        key = f'<x id="IMG{len(store)}"/>'
        store[key] = m.group(0)
        return key

    protected = re.sub(r'!\[[^\]]*\]\((/[^)]+)\)', _sub, body)
    return protected, store


def _restore_images(body, store):
    for key, val in store.items():
        body = body.replace(key, val)
    return body


def _protect_file_cards(body):
    """Notion 첨부 카드(<div class="notion-file">…</div>)를 앞뒤 공백째 placeholder 로 감춘다.

    카드 HTML 을 DeepL 에 보내면 span 사이로 '.pdf' 를 옮기고 '</div>' 를 다음 줄 목록
    마커 자리에 'div' 로 남긴다. 파일명·크기는 번역 대상이 아니므로 통째로 되돌린다.
    """
    store = {}

    def _sub(m):
        key = f'<x id="FILE{len(store)}"/>'
        store[key] = m.group(0)
        return key

    protected = re.sub(r'\n?[ \t]*<div class="notion-(?:file|callout-icon)">.*?</div>\n*', _sub, body)
    return protected, store


def _restore_file_cards(body, store):
    """DeepL 이 placeholder 를 앞 줄 끝으로 올리거나 빈 줄을 먹어도 원래 줄 배치로 되돌린다.
    한 번의 치환으로 처리해야 연속 카드에서 앞 카드가 넣은 빈 줄을 뒤 카드가 먹지 않는다."""
    if not store:
        return body
    return re.sub(r'[ \t]*\n*[ \t]*(<x id="FILE\d+"/>)\n*',
                  lambda m: store.get(m.group(1), m.group(0)), body)


def _protect_cell_breaks(body):
    """표 줄(GFM '|' · HTML <td>/<th>)의 <br> 을 뒤따르는 글머리째 placeholder 로 감춘다.

    그대로 보내면 DeepL 이 <br> 뒤에서 줄을 바꿔 행을 끊고 '•' 를 앞 항목 끝으로 옮긴다.
    """
    store = {}

    def _sub(m):
        key = f'<x id="BR{len(store)}"/>'
        store[key] = m.group(0)
        return key

    def _line(m):
        return re.sub(r'<br ?/?>(?:[ \t]*•[ \t]*)?', _sub, m.group(0))

    return re.sub(r'(?m)^(?:\||<t[dh][ >]).*$', _line, body), store


def _restore_cell_breaks(body, store):
    return re.sub(r'\s*(<x id="BR\d+"/>)\s*', lambda m: store.get(m.group(1), m.group(0)), body)


def _protect_blockquotes(body):
    """blockquote '> ' 마커를 placeholder 태그로 보호.

    tag_handling="html" 이 <x .../> 를 그대로 보존하므로 DeepL 이 '> ' 를 태그 이름으로
    바꿔먹는 것을 막는다. 내용이 있는 줄은 BQ, 빈 '>' 줄은 BQE 로 구분한다 —
    분리된 마커를 다시 붙일 때(_rejoin_blockquote_markers) 빈 줄이 뒤 문단을
    끌어당기면 안 되기 때문.
    """
    store = {}

    def _sub(m):
        line_end = body.find("\n", m.end())
        rest = body[m.end():] if line_end == -1 else body[m.end():line_end]
        kind = "BQ" if rest.strip() else "BQE"
        key = f'<x id="{kind}{len(store)}"/>'
        store[key] = m.group(0)
        return key

    return re.sub(r'^> ?', _sub, body, flags=re.MULTILINE), store


def _restore_blockquotes(body, store):
    for key, val in store.items():
        body = body.replace(key, val)
    return body


def _rejoin_ol_markers(body):
    """DeepL 이 떼어낸 숫자 목록 마커를 본문에 다시 붙이고 구분자를 '.' 로 되돌린다.

    보호 시 '<x id="OL0"/>. ' 형태로 내보내는데, DeepL 은 태그만 앞 줄에 남기고
    나머지를 다음 문단으로 밀며 구분자를 ':' 로 바꾸기도 한다. 그대로 복원하면
    '1' 과 ': 노이즈 제거' 가 따로 놀아 목록이 통째로 깨진다
    (실제 사례: /en/blog/3 음성분석 5단계).

    구분자를 항상 '.' 로 통일한다 — ':' ';' '?' 로는 마크다운 목록이 되지 않는다.
    구분자를 통째로 떨어뜨린 경우에도 '.' 를 넣어 붙인다.
    다음 블록이 주석·다른 placeholder 면 붙이지 않는다 (제목·인용문과 같은 이유).
    """
    return re.sub(r'(<x id="OL\d+"/>)\n+[ \t]*[.:;?,!]?[ \t]*(?!<x id=|<!--)(?=\S)',
                  r'\1. ', body)


# 문장이 끝났다고 볼 수 있는 꼬리 — 이걸로 끝나면 구분선 위 문단은 완결된 것으로 본다.
_SENTENCE_TAIL = ('.', '!', '?', ':', ';', '"', "'", ')', ']', '*', '`', '”', '」', '|')
# 문장 조각으로 보지 않는 줄머리 — 제목·목록·인용·표·코드·주석·placeholder
_NOT_A_FRAGMENT = re.compile(r'^\s*(#{1,6} |[-*+] |\d+[.)] |> |\| |```|<!--|<x id=|__CODE\d+__)')


def _rejoin_sentence_across_hr(body, hr_token):
    """구분선 위로 올라간 문장 앞부분을 아래 문단 앞으로 되돌린다.

    DeepL 은 영어 어순에 맞추느라 문장 앞머리를 구분선(<x id="HR"/>) 위로 옮긴다:
      'If you apply' / '---' / '`faster-whisper large-v3` directly to …'
    KO 원문은 구분선이 문단보다 앞이므로, 조각을 아래 문단 앞에 붙이면 원문 구조가
    복원된다 (실제 사례: /en/blog/4·6, 9개 파일 11곳).

    보수적으로만 움직인다 — 구분선 바로 위 문단이 문장 종결 부호로 끝나지 않고,
    제목·목록·표·주석·placeholder 도 아닐 때만. 완결된 문단은 건드리지 않는다.
    """
    # DeepL 응답에서는 구분선이 아직 placeholder라 문장 조각과 같은 줄에 붙어 나온다
    # ('If you apply <x id="HR"/>'). 먼저 줄을 갈라 아래 로직이 볼 수 있게 한다.
    esc = re.escape(hr_token)
    body = re.sub(rf'(?m)^((?:(?!{esc}).)*\S)[ \t]*{esc}[ \t]*$',
                  lambda m: f'{m.group(1)}\n\n{hr_token}', body)

    lines = body.split('\n')
    out = []
    for i, line in enumerate(lines):
        if line.strip() != hr_token:
            out.append(line)
            continue
        # 위쪽에서 마지막 비어있지 않은 줄 찾기
        j = len(out) - 1
        while j >= 0 and not out[j].strip():
            j -= 1
        if j < 0:
            out.append(line)
            continue
        frag = out[j].strip()
        if frag.endswith(_SENTENCE_TAIL) or _NOT_A_FRAGMENT.match(frag):
            out.append(line)
            continue
        # 아래쪽에서 첫 비어있지 않은 줄 찾기
        k = i + 1
        while k < len(lines) and not lines[k].strip():
            k += 1
        if k >= len(lines) or _NOT_A_FRAGMENT.match(lines[k].strip()):
            out.append(line)
            continue
        # 긴 문단은 마침표 없이 끝난 완결 문단일 수 있다 — 아래가 소문자로 이어질 때만
        # 문장이 갈린 것으로 본다 ('… episodes of a' / --- / 'drama—into …', /en/blog/8).
        if len(frag) > 120 and not lines[k].lstrip()[:1].islower():
            out.append(line)
            continue
        del out[j]
        while out and not out[-1].strip():
            out.pop()
        out.extend(['', line])
        lines[k] = f"{frag} {lines[k].lstrip()}"
    return '\n'.join(out)


def _rejoin_sentence_across_image(body, standalone):
    """이미지 앞으로 올라간 문장 앞머리를 이미지 아래 문단으로 되돌린다.

    실제 응답 (/en/blog/2): 'The <x id="IMG5"/>\n\nsearched segments are assembled …'
    — 복원하면 'The ![image](…)' 가 되어 이미지가 문단 안으로 들어가고 문장이 갈린다.

    KO 원문에서 혼자 한 줄을 차지하던 이미지(standalone)만 다룬다. 앞 글이 완결된
    문장이면 줄만 가른다.
    """
    pat = re.compile(r'(?m)^(?P<head>[^\n]*?\S)[ \t]*(?P<img><x id="IMG\d+"/>)[ \t]*$'
                     r'(?:\n+(?P<next>[^\n]+))?')

    def _fix(m):
        head, img, nxt = m.group('head'), m.group('img'), m.group('next')
        if img not in standalone or _NOT_A_FRAGMENT.match(head):
            return m.group(0)
        if head.endswith(_SENTENCE_TAIL) or nxt is None or _NOT_A_FRAGMENT.match(nxt):
            tail = f'\n\n{nxt}' if nxt is not None else ''
            return f'{head}\n\n{img}{tail}'
        return f'{img}\n\n{head} {nxt.lstrip()}'

    return pat.sub(_fix, body)


def _return_blockquote_marker_to_line_start(body):
    """문장 한가운데로 옮겨진 인용문 마커를 줄머리로 되돌린다.

    실제 응답 (/en/blog/2): 'We decided to adopt an <x id="BQ0"/>\n\nOpenWeight model …'
    — 그대로 복원하면 인용문이 일반 문단으로 풀리고 '>' 가 본문에 찍힌다.
    KO 원문의 마커는 항상 줄머리이므로, 같은 줄 앞쪽 글은 인용문 안에 있던 것이다.
    앞 글이 완결된 문장이면 별개 문단으로 보고 줄만 가른다.
    """
    def _fix(m):
        head, marker = m.group(1), m.group(2)
        if head.endswith(_SENTENCE_TAIL):
            return f'{head}\n\n{marker}'
        return f'{marker}{head} '

    return re.sub(r'(?m)^([^\n<]*\S)[ \t]*(<x id="BQ\d+"/>)\n*[ \t]*', _fix, body)


def _return_midline_blockquote_marker(body):
    """문장 중간으로 옮겨진 '> ' 를 줄머리로 되돌린다. 코드블록 안은 건드리지 않는다.

    코드까지 적용하면 'def f(x) -> int:' 가 '> def f(x) - int:' 로 깨진다 (/en/blog/4·7).
    """
    parts = re.split(r'(?ms)(^```.*?^```[ \t]*$)', body)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r'^([A-Za-z][^>\n]*\S)(> +)(\S)', r'> \1 \3', parts[i], flags=re.MULTILINE)
    return ''.join(parts)


def _drop_stray_bold_closer(body):
    """줄 끝에 홀로 남은 '**' 를 지운다.

    DeepL 이 굵게 범위를 문장 앞쪽으로 옮기면서 원래 닫는 마커를 남긴다:
      '- I had **not yet determined a method** for grouping … scenes.**'
    '**' 가 홀수인데 줄이 '**' 로 끝나면 마지막 것은 짝이 없다.
    """
    def _fix(m):
        line = m.group(0)
        return line[:-2].rstrip() if line.count('**') % 2 else line

    return re.sub(r'(?m)^.*\*\*.*\S\*\*$', _fix, body)


def _unglue_html_comments(body):
    """DeepL 이 마커 placeholder 뒤에 붙여 내보낸 HTML 주석을 마커 앞으로 되돌린다.

    실제 응답: '<x id="HDR1"/><!--truncate-->\\n\\n  Collect' — 그대로 복원하면
    '### <!--truncate-->' 라는 제목이 생기고 진짜 제목 텍스트는 문단으로 떨어진다
    (실제 사례: /en/blog/7·8·16·19·20).

    KO 원문은 <!--truncate--> 가 항상 제목보다 앞에 오므로, 앞으로 옮기는 것이
    원문 순서를 되살리는 것이기도 하다.
    """
    body = re.sub(r'(<x id="(?:HDR|BQ|OL)\d+"/>)(<!--.*?-->)', r'\2\n\n\1', body)
    # 마커와 본문 사이에 한 줄 띄고 끼어든 경우 (목록에서 관측)
    return re.sub(r'(<x id="(?:HDR|BQ|OL)\d+"/>)\n+[ \t]*(<!--.*?-->)\n+', r'\2\n\n\1\n\n', body)


_SINGLE_STAR = re.compile(r'(?<!\*)\*(?!\*)')


def _repair_marker_inside_emphasis(body):
    """이탤릭 캡션 한가운데로 끼어든 제목 마커를 캡션 뒤로 빼낸다.

    DeepL 은 placeholder 를 문장 안쪽으로 옮기기도 한다. 실제 응답 (/en/blog/1):
      '*The\\n\\n<x id="HDR7"/>\\n\\nfinal result: … deployed* Conclusion'
    이대로 재결합하면 '### final result: … deployed* Conclusion' 이라는
    캡션 반쪽짜리 제목이 생긴다.

    앞 문단의 '*' 가 닫히지 않았을 때만 움직인다 — 닫는 '*' 까지가 캡션이고
    그 뒤가 진짜 제목 텍스트다. 뒤가 비면 제목을 비워 두고 _fill_empty_headings
    가 KO 원문으로 채우게 둔다.
    """
    pat = re.compile(r'(?m)^(?P<prev>[^\n]*\S)\n\n(?P<marker><x id="HDR\d+"/>)\n\n(?P<after>[^\n]*\S)$')

    def _fix(m):
        prev, marker, after = m.group('prev'), m.group('marker'), m.group('after')
        if len(_SINGLE_STAR.findall(prev)) % 2 == 0:
            return m.group(0)                      # 강조가 닫혀 있다 — 정상
        close = _SINGLE_STAR.search(after)
        if not close:
            return m.group(0)                      # 닫는 '*' 가 없으면 판단 불가
        caption = f'{prev} {after[:close.end()]}'
        heading = after[close.end():].strip()
        return f'{caption}\n\n{marker} {heading}'.rstrip()

    return pat.sub(_fix, body)


def _rejoin_marker_tags(body, prefix, sep=" "):
    """DeepL 이 마커 placeholder 와 본문 사이에 넣은 줄바꿈을 제거해 다시 한 줄로 만든다.

    DeepL 은 문맥이 길어지면 <x id="…"/> 를 뒤따르던 본문에서 떼어내 별도 줄로 내보낸다.
    그대로 복원하면 마커만 남은 빈 블록 + 밖으로 떨어진 문단이 된다
    (실제 사례: '<x id="BQ1"/>\\n\\nTable Implementation' → 빈 인용문 /en/blog/6,
     '<x id="HDR1"/>\\n\\n\\n\\nConclusion' → 빈 제목 /en/blog/14).

    뒤가 또 다른 같은 종류 마커면 붙이지 않는다 — 붙이면 '> > ' 중첩 인용이나
    제목 마커 중복이 된다. 본문은 연속 마커 중 마지막 것에만 붙는다.
    구분선(HR) 과 HTML 주석(<!--truncate--> 등) 도 붙이지 않는다 — 본문이 통째로
    유실됐을 때 다음 블록을 제목 안으로 끌어올려 '### ---' · '### <!--truncate-->'
    를 만들고, 빈 제목 복구(_fill_empty_headings)까지 막는다.

    Args:
        prefix: 마커 종류 ("BQ" 는 BQE(빈 인용 줄)까지 함께 걸러진다).
        sep: 마커와 본문 사이에 되돌릴 구분자 — 인용문은 "", 제목은 " ".
    """
    pat = rf'(<x id="{prefix}\d+"/>)\n+[ \t]*(?!<x id="(?:HR|{prefix})|<!--)(?=\S)'
    return re.sub(pat, lambda m: m.group(1) + sep, body)


def _rejoin_blockquote_markers(body):
    """인용문 마커 재결합 — 마커와 본문 사이에 구분자가 없다."""
    return _rejoin_marker_tags(body, "BQ", sep="")


_HTML_TAGS = set("""a abbr b blockquote br caption code col colgroup dd del details div dl dt em figcaption figure
h1 h2 h3 h4 h5 h6 hr i img ins kbd li mark ol p pre s small span strong sub summary sup table tbody td tfoot th
thead tr u ul""".split())


def _escape_ascii_placeholders(body):
    """html.unescape 가 되살린 <host>·<port> 같은 자리표시를 글자로 되돌린다 (태그로 해석되면 화면에서 사라짐).
    인라인 코드·코드블록이 복원되기 전에 호출해야 코드 안은 건드리지 않는다."""
    return re.sub(
        r'<(/?)([A-Za-z][\w-]*)>',
        lambda m: m.group(0) if m.group(2).lower() in _HTML_TAGS else f'&lt;{m.group(1)}{m.group(2)}&gt;',
        body,
    )


def _protect_inline_code(body):
    store = {}
    result = []
    i = 0
    for m in re.finditer(r'``[^`]+``|`[^`\n]+`', body):
        result.append(body[i:m.start()])
        key = f'__INLINE{len(store)}__'
        store[key] = m.group(0)
        result.append(key)
        i = m.end()
    result.append(body[i:])
    return ''.join(result), store


def _restore_inline_code(body, store):
    for key, val in store.items():
        body = body.replace(key, val)
    return body


_DEEPL_RETRY_STATUS = {408, 429, 500, 502, 503, 504}
_DEEPL_ATTEMPTS = 4


def _deepl_request(text, **extra):
    """DeepL 호출. 일시 오류는 재시도하고, 끝내 실패하면 예외를 던진다.

    실패 시 원문을 돌려주면 한글 본문이 EN 파일로 쓰이고 해시까지 캐시돼
    다음 실행에서도 재번역되지 않는다 (실제 사례: 2026-10-12 숏폼-2, 408).
    """
    endpoint = (
        "https://api-free.deepl.com/v2/translate"
        if DEEPL_API_KEY.endswith(":fx")
        else "https://api.deepl.com/v2/translate"
    )
    last_error = "응답 없음"
    for attempt in range(1, _DEEPL_ATTEMPTS + 1):
        try:
            resp = requests.post(
                endpoint,
                headers={"Authorization": f"DeepL-Auth-Key {DEEPL_API_KEY}"},
                json={"text": [text], "source_lang": "KO", "target_lang": "EN-US", **extra},
            )
        except requests.exceptions.RequestException as e:
            last_error = f"{type(e).__name__}: {e}"
            retryable = True
        else:
            if resp.status_code == 200:
                return resp.json()["translations"][0]["text"]
            last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
            retryable = resp.status_code in _DEEPL_RETRY_STATUS
        log(f"DeepL 오류 (시도 {attempt}/{_DEEPL_ATTEMPTS}): {last_error}")
        if not retryable:
            break
        if attempt < _DEEPL_ATTEMPTS:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"DeepL 번역 실패: {last_error}")


def translate_with_deepl(text):
    if not text.strip():
        return text
    # splitting_tags: <x …/> placeholder 를 문장 경계로 알린다. 없으면 DeepL 이 placeholder 를
    # 문장 안의 인라인 요소로 보고 앞뒤 블록을 한 문장으로 엮어 어순대로 뒤섞는다
    # (마커 분리·문장 조각 이동 등 아래 복구 로직 대부분이 다루는 증상의 원인).
    return _deepl_request(text, tag_handling="html", splitting_tags=["x"])


def clean_frontmatter_value(text):
    """DeepL 번역 결과를 frontmatter `key: "..."` 값으로 안전하게 정리.
    HTML 엔티티(&quot; 등)를 되돌리고, YAML 큰따옴표 문자열을 깨는 내부 " 를 \\" 로 이스케이프."""
    return html.unescape(text).replace('"', '\\"')


# Notion 제목 끝 줄바꿈이 따옴표 안에 들어오면 값이 두 줄이 된다 — [^"] 로 줄을 넘겨 잡는다.
_TITLE_RE = re.compile(r'^title: "((?:[^"\\]|\\.)*)"', re.MULTILINE)


def _translate_title(kr_title):
    """제목을 번역하되 정렬 접두('08_')와 건수 접미('1건')는 DeepL 에 보내지 않는다.

    통째로 보내면 둘이 섞여 '08_1 Post on …', '12_1 Report on …' 처럼 번호가 바뀐 듯한
    제목이 나오고, '1건' 표기도 글마다 달라진다 ((1) · 1 entry · 1 item · One …).
    건수 접미는 EN 제목에 옮기지 않는다 — '(1)' 은 영어 독자에게 뜻이 통하지 않는다.
    """
    m = re.match(r'^(\d+_)?(.*?)(?:\s+(\d+)건)?$', kr_title)
    prefix, core = m.group(1) or '', m.group(2)
    en = clean_frontmatter_value(translate_with_deepl(core)).strip()
    return f"{prefix}{en}"


def translate_with_deepl_plain(text):
    """tag_handling 없이 번역 — mermaid·코드 주석용."""
    if not text.strip():
        return text
    return _deepl_request(text)


def _protect_inline_in_line(line):
    """한 줄 내 인라인 코드를 플레이스홀더로 보호. (store, protected_line) 반환."""
    store = {}

    def _sub(m):
        key = f'\x01INLN{len(store)}\x01'
        store[key] = m.group(0)
        return key

    protected = re.sub(r'``[^`]+``|`[^`\n]+`', _sub, line)
    return store, protected


def _pretranslate_mermaid_blocks(body):
    """Mermaid 블록 내 한국어를 사전 번역. 인라인 코드는 보호."""
    def _handle(m):
        content = m.group(1)
        if not _KO_RE.search(content):
            return m.group(0)
        inline_store = {}

        def _sub(im):
            key = f'\x01INMER{len(inline_store)}\x01'
            inline_store[key] = im.group(0)
            return key

        protected = re.sub(r'``[^`]+``|`[^`\n]+`', _sub, content)
        translated = translate_with_deepl_plain(protected)
        for key, val in inline_store.items():
            translated = translated.replace(key, val)
        return f'```mermaid\n{translated.rstrip()}\n```'

    return re.sub(r'```mermaid\n([\s\S]*?)\n```', _handle, body)


def _pretranslate_all_code_korean(body):
    """모든 코드 블록 (no-lang 포함, mermaid 제외) 내 한국어가 포함된 줄을 사전 번역."""
    def _handle(m):
        lang = m.group(1).strip().lower()
        if lang == 'mermaid':
            return m.group(0)
        content = m.group(2)
        if not _KO_RE.search(content):
            return m.group(0)

        lines = content.split('\n')
        changed = False
        for i, line in enumerate(lines):
            if not _KO_RE.search(line):
                continue
            inline_store, protected = _protect_inline_in_line(line)
            translated = translate_with_deepl_plain(protected)
            for key, val in inline_store.items():
                translated = translated.replace(key, val)
            if translated.strip():
                lines[i] = translated
                changed = True

        if not changed:
            return m.group(0)
        return f'```{m.group(1)}\n' + '\n'.join(lines) + '```'

    return re.sub(r'```(\w*)\n([\s\S]*?)```', _handle, body)


def load_hashes():
    if os.path.exists(HASH_FILE):
        with open(HASH_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_hashes(hashes):
    with open(HASH_FILE, "w", encoding="utf-8") as f:
        json.dump(hashes, f, ensure_ascii=False, indent=2)


def _normalize_cached(cached):
    if isinstance(cached, str):
        return {"body_hash": cached, "slug": None, "sidebar_position": None}
    return cached if isinstance(cached, dict) else {}


def _frontmatter_key(frontmatter_str):
    lines = frontmatter_str.split('\n')
    key_lines = [l for l in lines if l and l not in ('---',)
                 and not l.startswith('title:') and not l.startswith('id:')]
    return hashlib.sha256('\n'.join(key_lines).encode()).hexdigest()


def kr_to_en_path(kr_path):
    """KR 소스 경로 → EN 출력 경로 반환."""
    if kr_path.startswith("docs/"):
        return EN_DOCS_DIR + kr_path[len("docs/"):]
    if kr_path.startswith("blog/"):
        return EN_BLOG_DIR + kr_path[len("blog/"):]
    return None


def collect_source_files():
    """docs/ + blog/ 하위 모든 .md 파일 경로 반환."""
    files = []
    for base in ("docs/", "blog/"):
        if not os.path.isdir(base):
            continue
        for dirpath, _dirs, filenames in os.walk(base):
            for fname in sorted(filenames):
                if fname.endswith(".md"):
                    files.append(os.path.join(dirpath, fname).replace("\\", "/"))
    return files


def cleanup_stale_en_files(source_files):
    """EN 디렉토리에 있으나 KR 소스가 없는 스테일 파일 삭제."""
    source_set = set(source_files)
    for en_base in (EN_DOCS_DIR, EN_BLOG_DIR):
        if not os.path.isdir(en_base):
            continue
        for dirpath, _dirs, filenames in os.walk(en_base):
            for fname in filenames:
                if not fname.endswith(".md"):
                    continue
                en_path = os.path.join(dirpath, fname).replace("\\", "/")
                if en_base == EN_DOCS_DIR:
                    kr_path = "docs/" + en_path[len(EN_DOCS_DIR):]
                else:
                    kr_path = "blog/" + en_path[len(EN_BLOG_DIR):]
                if kr_path not in source_set:
                    os.remove(en_path)
                    log(f"스테일 EN 파일 삭제: {en_path}")


def _fill_empty_headings(en_body, kr_body):
    """DeepL 이 통째로 빼먹은 제목 텍스트를 KO 원문 단독 번역으로 채운다.

    마커 재결합(_rejoin_marker_tags)은 '떨어진' 텍스트를 도로 붙이는 것이라
    아예 사라진 경우는 못 고친다 — '### 마무리' 가 '### ' 로 나온 실제 사례
    (/en/blog/11). 제목 개수는 마커 보호 덕에 KO 와 항상 같으므로 순서로 짝짓는다.

    코드블록이 placeholder 로 치환된 상태에서 불러야 한다 — 그렇지 않으면
    bash 주석('# ...')이 제목으로 세어져 짝이 어긋난다.
    """
    kr_titles = re.findall(r'(?m)^#{1,6} +(.+?)\s*$', kr_body)
    lines = en_body.split('\n')
    idx = -1
    for i, line in enumerate(lines):
        m = re.match(r'^(#{1,6})\s*(.*)$', line)
        if not m:
            continue
        idx += 1
        if m.group(2).strip() or idx >= len(kr_titles):
            continue
        lines[i] = f"{m.group(1)} {html.unescape(translate_with_deepl_plain(kr_titles[idx])).strip()}"
    return '\n'.join(lines)

def translate_authors_yml(hashes):
    """blog/authors.yml 의 역할 라벨(title·description)만 영어화해 EN 로케일용으로 쓴다.

    Docusaurus 는 i18n/<locale>/docusaurus-plugin-content-blog/authors.yml 이 있으면
    그걸 쓴다. 이게 없어 EN 블로그 전 페이지와 /en/blog/authors/* 에 'SceneMakerAI 팀'
    이 한글로 노출됐다.

    `name` 은 사람 이름이라 번역하지 않는다 — 로마자 표기는 본인이 정할 일이다.
    YAML 파서를 거치지 않고 줄 단위로 바꾼다: 순서·주석·들여쓰기가 그대로 남아
    KR 원본과 diff 가 읽히기 때문.
    """
    if not os.path.exists(KR_AUTHORS_YML):
        return
    raw = open(KR_AUTHORS_YML, encoding="utf-8").read()
    digest = hashlib.sha256(raw.encode()).hexdigest()
    cached = _normalize_cached(hashes.get(KR_AUTHORS_YML))
    if cached.get("body_hash") == digest and os.path.exists(EN_AUTHORS_YML):
        return

    memo = {}

    def _line(m):
        indent, key, val = m.group(1), m.group(2), m.group(3).strip()
        if not _KO_RE.search(val):
            return m.group(0)
        if val not in memo:
            memo[val] = html.unescape(translate_with_deepl_plain(val)).strip()
        return f"{indent}{key}: {memo[val]}"

    out = re.sub(r'(?m)^( +)(title|description): (.+)$', _line, raw)
    os.makedirs(os.path.dirname(EN_AUTHORS_YML), exist_ok=True)
    with open(EN_AUTHORS_YML, "w", encoding="utf-8") as f:
        f.write(out)
    hashes[KR_AUTHORS_YML] = {"body_hash": digest, "slug": None, "sidebar_position": None}
    log(f"{KR_AUTHORS_YML} → {EN_AUTHORS_YML} (역할 라벨 {len(memo)}건 번역)")
def _translate_frontmatter_tags(en_frontmatter):
    """frontmatter `tags: [...]` 중 한글 항목만 영어화한다.

    태그는 EN 페이지 하단 'Tags:' 와 /en/blog/tags/<태그>/ URL 을 만든다.
    한글 태그를 그대로 두면 EN 로케일에 한글 라벨·한글 URL 이 생긴다
    (실제 사례: /en/blog/tags/업데이트-필요/).

    영문 태그(rag, milvus 등)는 건드리지 않는다 — 번역하면 KR/EN 태그가
    불필요하게 갈린다.
    """
    m = re.search(r'^tags: \[(.+)\]$', en_frontmatter, re.MULTILINE)
    if not m:
        return en_frontmatter
    items = [t.strip() for t in m.group(1).split(',')]
    if not any(_KO_RE.search(t) for t in items):
        return en_frontmatter
    en_items = [html.unescape(translate_with_deepl_plain(t)).strip() if _KO_RE.search(t) else t
                for t in items]
    return en_frontmatter.replace(m.group(0), f'tags: [{", ".join(en_items)}]', 1)


def translate_file(kr_path, hashes):
    with open(kr_path, encoding="utf-8") as f:
        content = f.read()

    match = re.match(r"^(---\n.*?\n---\n\n)(.*)", content, re.DOTALL)
    if not match:
        log(f"frontmatter 없음, 스킵: {kr_path}")
        return

    frontmatter = match.group(1)
    body = match.group(2)
    body_hash = hashlib.sha256(body.encode()).hexdigest()

    slug_m = re.search(r'^slug:\s*"(.+)"', frontmatter, re.MULTILINE)
    pos_m  = re.search(r'^sidebar_position:\s*(\d+)', frontmatter, re.MULTILINE)
    slug = slug_m.group(1) if slug_m else ""
    pos  = pos_m.group(1)  if pos_m  else ""

    cached    = _normalize_cached(hashes.get(kr_path, {}))
    fm_hash   = _frontmatter_key(frontmatter)
    body_same = (cached.get("body_hash") == body_hash)
    meta_same = (cached.get("slug") == slug
                 and cached.get("sidebar_position") == pos
                 and cached.get("frontmatter_hash", "") == fm_hash)

    if body_same and meta_same:
        log(f"변경 없음, 스킵: {kr_path}")
        return

    en_path = kr_to_en_path(kr_path)
    if en_path is None:
        return
    os.makedirs(os.path.dirname(en_path), exist_ok=True)

    # id 필드 제거 (로케일 매칭은 파일 경로로 처리)
    en_frontmatter = re.sub(r'^id: .+\n', '', frontmatter, count=1, flags=re.MULTILINE)
    en_frontmatter = _translate_frontmatter_tags(en_frontmatter)

    def _new_cache():
        return {"body_hash": body_hash, "slug": slug, "sidebar_position": pos, "frontmatter_hash": fm_hash}

    if body_same and os.path.exists(en_path):
        with open(en_path, encoding="utf-8") as f:
            existing_en = f.read()
        en_match = re.match(r"^(---\n.*?\n---\n\n)(.*)", existing_en, re.DOTALL)
        if en_match and en_match.group(2).strip():
            kr_title_m = _TITLE_RE.search(en_frontmatter)
            en_title_m = _TITLE_RE.search(en_match.group(1))
            if kr_title_m and en_title_m:
                en_frontmatter = en_frontmatter.replace(kr_title_m.group(0), en_title_m.group(0), 1)
            kr_desc_m = re.search(r'^description: "(.+)"', en_frontmatter, re.MULTILINE)
            en_desc_m = re.search(r'^description: "(.+)"', en_match.group(1), re.MULTILINE)
            if kr_desc_m:
                if en_desc_m and en_desc_m.group(1) != kr_desc_m.group(1):
                    en_frontmatter = en_frontmatter.replace(
                        f'description: "{kr_desc_m.group(1)}"',
                        f'description: "{en_desc_m.group(1)}"', 1
                    )
                else:
                    en_desc = clean_frontmatter_value(translate_with_deepl(kr_desc_m.group(1)))
                    en_frontmatter = en_frontmatter.replace(
                        f'description: "{kr_desc_m.group(1)}"',
                        f'description: "{en_desc}"', 1
                    )
            with open(en_path, "w", encoding="utf-8") as f:
                f.write(en_frontmatter + en_match.group(2))
            hashes[kr_path] = _new_cache()
            log(f"frontmatter 동기화 (본문 동일): {kr_path} → {en_path}")
            return

    # 전체 번역
    title_match = _TITLE_RE.search(en_frontmatter)
    if title_match:
        en_title = _translate_title(re.sub(r'\s+', ' ', title_match.group(1)).strip())
        en_frontmatter = en_frontmatter.replace(title_match.group(0), f'title: "{en_title}"', 1)

    desc_match = re.search(r'^description: "(.+)"', en_frontmatter, re.MULTILINE)
    if desc_match:
        kr_desc = desc_match.group(1)
        en_desc = clean_frontmatter_value(translate_with_deepl(kr_desc))
        en_frontmatter = en_frontmatter.replace(f'description: "{kr_desc}"', f'description: "{en_desc}"', 1)

    # 사전 번역: mermaid 블록 + 모든 코드 블록 한국어 줄 (인라인 코드는 보호됨)
    body = _pretranslate_mermaid_blocks(body)
    body = _pretranslate_all_code_korean(body)
    body_no_code, code_store = _protect_code_blocks(body)
    body_no_inline, inline_store = _protect_inline_code(body_no_code)
    # Protect blockquote > markers — DeepL with tag_handling="html" can replace "> " with tag names
    body_no_inline, _bq_store = _protect_blockquotes(body_no_inline)
    # DeepL converts <hr/> to "---" which merges with next headings
    # Use an HTML tag placeholder: tag_handling="html" preserves <x ...> tags exactly
    _HR = '<x id="HR"/>'
    body_protected = re.sub(r'(?m)^---$', _HR, body_no_inline)
    # Protect heading markers (# ## ### etc.) — DeepL separates them from content, leaving empty headings
    _hdr_store: dict[str, str] = {}

    def _protect_hdr(m: re.Match) -> str:
        key = f'<x id="HDR{len(_hdr_store)}"/>'
        _hdr_store[key] = m.group(1)
        return f'{key} '

    body_protected = re.sub(r'(?m)^(#{1,6}) ', _protect_hdr, body_protected)
    # Protect ordered list markers (e.g. "2. **item**") — DeepL can corrupt them to "details." etc.
    # after </details> context; <x> tags are preserved exactly by tag_handling="html"
    _ol_store: dict[str, str] = {}

    def _protect_ol(m: re.Match) -> str:
        key = f'<x id="OL{len(_ol_store)}"/>'
        _ol_store[key] = m.group(2)          # group 2 = the number
        return f'{m.group(1)}{key}. '        # group 1 = leading spaces

    body_protected = re.sub(r'(?m)^( *)(\d+)\. ', _protect_ol, body_protected)
    # Protect images — hide the whole ![alt](/url) so DeepL can't translate Korean
    # path segments nor relocate the closing ) onto a new line (breaks the image)
    body_protected, _img_store = _protect_images(body_protected)
    body_protected, _file_store = _protect_file_cards(body_protected)
    body_protected, _br_store = _protect_cell_breaks(body_protected)
    _standalone_imgs = {k for k in _img_store
                        if re.search(rf'(?m)^{re.escape(k)}[ \t]*$', body_protected)}
    # 코드블록 placeholder('__CODE0__')는 DeepL 에게 일반 단어라 문장에 섞이고 구분선과
    # 자리가 바뀐다 ('GPU__CODE0__', /en/blog/3·11). 태그로 바꿔 문장 경계로 만든다.
    body_protected = re.sub(r'__CODE(\d+)__', r'<x id="CODE\1"/>', body_protected)
    # 혼자 한 줄인 HTML 주석(<!--truncate-->)도 같은 이유로 감춘다 — DeepL 이 앞 문장 위로
    # 옮기거나 뒤 문단에 붙인다 (/en/blog/1·16·19).
    _cmt_store: dict[str, str] = {}

    def _protect_cmt(m: re.Match) -> str:
        key = f'<x id="CMT{len(_cmt_store)}"/>'
        _cmt_store[key] = m.group(1)
        return key

    body_protected = re.sub(r'(?m)^(<!--.*?-->)[ \t]*$', _protect_cmt, body_protected)
    translated = translate_with_deepl(body_protected) if body_no_inline.strip() else body_protected
    translated = _restore_cell_breaks(translated, _br_store)
    # splitting_tags 를 쓰면 DeepL 이 placeholder 앞뒤 빈 줄을 먹는다 — 독립 블록으로 되돌린다.
    translated = re.sub(r'\n*([ \t]*)<x id="CODE(\d+)"/>[ \t]*\n*', r'\n\n\1__CODE\2__\n\n', translated)
    for _key, _cmt in _cmt_store.items():
        translated = re.sub(rf'\n*[ \t]*{re.escape(_key)}[ \t]*\n*', f'\n\n{_cmt}\n\n', translated)
    # 주석 위치 복원이 먼저다 — 마커와 본문 사이에 낀 주석을 치워야 재결합이 붙는다.
    translated = _unglue_html_comments(translated)
    # DeepL 이 제목 마커 앞에 공백을 넣는다 — 들여쓴 제목은 목록 뒤에서 제목이 되지 않는다.
    translated = re.sub(r'(?m)^[ \t]+(?=<x id="HDR\d+"/>)', '', translated)
    translated = _rejoin_sentence_across_image(translated, _standalone_imgs)
    # splitting_tags 를 쓰면 DeepL 이 placeholder 뒤 빈 줄을 먹는다 ('<IMG>The searched …').
    for _key in _standalone_imgs:
        translated = re.sub(rf'\n*[ \t]*{re.escape(_key)}[ \t]*\n*', f'\n\n{_key}\n\n', translated)
    # 이미지 아래 목록의 첫 '-' 가 이미지 위 줄 끝으로 올라간 경우 (/en/blog/8):
    #   '**4-2. …**-' / <IMG> / 'Requesting …' / '- Scenes …'
    translated = re.sub(r'(?m)(\S)[ \t]*-\n+(<x id="IMG\d+"/>)\n+(?![-*+] )(\S[^\n]*\n)(?=[-*+] )',
                        r'\1\n\n\2\n\n- \3', translated)
    translated = _rejoin_ol_markers(translated)
    for key, num in _ol_store.items():
        translated = translated.replace(key, num)
    translated = _repair_marker_inside_emphasis(translated)
    translated = _rejoin_marker_tags(translated, "HDR")
    for key, markers in _hdr_store.items():
        translated = translated.replace(key, markers)
    translated = _fill_empty_headings(translated, body_no_code)
    translated = _rejoin_sentence_across_hr(translated, _HR)
    en_body = html.unescape(translated.replace(_HR, '\n\n---\n\n'))
    # Safety net: fix any ---# produced by DeepL converting <hr/> in older translations
    en_body = re.sub(r'^---(?=#{1,6} )', '---\n\n', en_body, flags=re.MULTILINE)
    # Safety net: DeepL strips space after heading markers (e.g. ###3. → ### 3.)
    en_body = re.sub(r'^(#{1,6})([^ #\n])', r'\1 \2', en_body, flags=re.MULTILINE)
    # Safety net: DeepL displaces heading marker to end of prior line
    # e.g. "content###\n\n 3.3. Title" → "content\n\n### 3.3. Title"
    en_body = re.sub(r'([^#\n])(#{1,6})\n+[ \t]*(\S)', r'\1\n\n\2 \3', en_body)
    # Safety net: DeepL separates heading marker from content with blank lines
    # e.g. "##\n\n2. Install Docker" → "## 2. Install Docker"
    en_body = re.sub(r'^(#{1,6})\n{1,3}([^#\n])', r'\1 \2', en_body, flags=re.MULTILINE)
    # Safety net: HRHR variants left when old null-byte placeholder was stripped by DeepL
    _HRHR = r'(?:\*\*HRHR\*\*|#HRHR#|-HRHR-|—HRHR—|\|HRHR\||HRHR)'
    en_body = re.sub(rf'^{_HRHR}$', '---', en_body, flags=re.MULTILINE)
    # Safety net: "****word" → "**word" — DeepL drops Korean in "**KO (EN)**" and adjacent ** merge
    en_body = re.sub(r'\*{4,}(\w)', r'**\1', en_body)
    # Safety net: DeepL prepends closing-tag name to following Markdown elements
    _TAG = r'(?:table|tbody|thead|tr|details|div|section|blockquote)'
    en_body = re.sub(rf'^{_TAG}(#{1,6} )', r'\1', en_body, flags=re.MULTILINE)
    # Bold: "tag*text**" → "**text**" (tag ate one * from opening **)
    en_body = re.sub(rf'^{_TAG}\*', '**', en_body, flags=re.MULTILINE)
    # Table row: "tag Cell | ..." → "| Cell | ..." (leading | was dropped)
    en_body = re.sub(rf'^{_TAG} ([^\n|]+\|)', r'| \1', en_body, flags=re.MULTILINE)
    # Safety net: DeepL removes blank lines after closing block HTML tags
    _BLOCK_CLOSE = r'</(table|tbody|thead|tr|details|div|section|blockquote)>'
    en_body = re.sub(rf'({_BLOCK_CLOSE})([^\n<])', r'\1\n\n\2', en_body)
    # Safety net: DeepL inserts blank lines after <br> inside table cells, breaking the row
    en_body = re.sub(r'(<br>)\n\n(?=[^|\n])', r'\1', en_body)
    en_body = re.sub(r'\n{3,}', '\n\n', en_body)
    en_body = _drop_stray_bold_closer(en_body)
    en_body = _escape_ascii_placeholders(en_body)
    en_body = _restore_inline_code(en_body, inline_store)
    en_body = _restore_code_blocks(en_body, code_store)
    en_body = _return_blockquote_marker_to_line_start(en_body)
    en_body = _rejoin_blockquote_markers(en_body)
    en_body = _restore_blockquotes(en_body, _bq_store)
    en_body = _restore_images(en_body, _img_store)
    en_body = _restore_file_cards(en_body, _file_store)
    # Safety net: DeepL relocates blockquote '> ' marker mid-sentence
    # e.g. "If an>  `code` ..." → "> If an `code` ..."
    en_body = _return_midline_blockquote_marker(en_body)

    with open(en_path, "w", encoding="utf-8") as f:
        f.write(en_frontmatter + en_body)

    hashes[kr_path] = _new_cache()
    log(f"{kr_path} → {en_path}")


def main():
    if not DEEPL_API_KEY:
        log("DEEPL_API_KEY 없음, 번역 건너뜀")
        sys.exit(0)

    hashes = load_hashes()
    source_files = collect_source_files()

    cleanup_stale_en_files(source_files)

    try:
        translate_authors_yml(hashes)
    except Exception as e:
        log(f"오류 (authors.yml): {e}")

    translated = 0
    errors = 0
    for kr_path in source_files:
        try:
            translate_file(kr_path, hashes)
            translated += 1
        except Exception as e:
            log(f"오류 ({kr_path}): {e}")
            errors += 1

    save_hashes(hashes)
    log(f"완료 — 처리: {translated}개, 오류: {errors}개")


if __name__ == "__main__":
    main()
