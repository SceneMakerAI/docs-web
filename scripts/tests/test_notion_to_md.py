"""
TC-4: Notion 페이지 삭제 → 로컬 파일 제거 (수동 파일 보호)
TC-5: last_edited 기반 스킵 (불필요한 파일 덮어쓰기 방지)
"""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import scripts.notion_to_md as n


# ── TC-4: Notion 삭제 → 로컬 파일 제거, 수동 파일 보호 ───────────────────────

class TestRemoveOrphans:

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _create_file(self, name: str, content: str = "# test") -> str:
        path = os.path.join(self.tmpdir, name)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(content)
        return path

    def test_synced_file_deleted_when_absent_from_notion(self):
        """Notion에서 삭제된 페이지에 해당하는 .md 파일이 로컬에서 제거됨."""
        synced_path = self._create_file("synced.md")
        previously_tracked = {synced_path}
        synced_files = set()  # Notion에 페이지 없음

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert not os.path.exists(synced_path), "Notion에서 삭제된 파일이 로컬에 남아 있음"

    def test_manual_file_preserved(self):
        """sync_map에 없는 수동 작성 파일은 삭제되지 않음."""
        manual_path = self._create_file("manual.md")
        previously_tracked = set()  # sync가 만든 파일이 아님
        synced_files = set()

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert os.path.exists(manual_path), "수동 파일이 삭제됨"

    def test_skip_files_preserved(self):
        """SKIP_FILES에 포함된 파일(overview.mdx)은 삭제되지 않음."""
        skip_path = self._create_file("overview.mdx")
        previously_tracked = {skip_path}
        synced_files = set()

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert os.path.exists(skip_path), "SKIP_FILES 파일이 삭제됨"

    def test_still_synced_file_not_deleted(self):
        """Notion에 여전히 존재하는 파일은 삭제되지 않음."""
        active_path = self._create_file("active.md")
        previously_tracked = {active_path}
        synced_files = {active_path}  # Notion에도 있음

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert os.path.exists(active_path), "현재 동기화된 파일이 삭제됨"

    def test_multiple_files_partial_delete(self):
        """일부만 Notion에서 삭제된 경우 해당 파일만 제거."""
        deleted_path = self._create_file("deleted.md")
        kept_path = self._create_file("kept.md")
        previously_tracked = {deleted_path, kept_path}
        synced_files = {kept_path}  # kept.md만 Notion에 있음

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert not os.path.exists(deleted_path), "삭제 대상 파일이 남아 있음"
        assert os.path.exists(kept_path), "보존 대상 파일이 삭제됨"

    def test_orphan_inside_subdir_deleted(self):
        """서브디렉토리 내부에서 Notion 페이지 하나만 삭제된 경우 해당 orphan .md만 제거.

        vision-bench/ 처럼 다른 파일이 살아있는 부모 디렉토리에서 자식 페이지 하나가
        Notion에서 삭제되면, 그 orphan .md 파일이 삭제되어야 한다 (사이드바 중복 방지).
        """
        parent_index = self._create_file("vision-bench/index.md")
        orphan_child = self._create_file("vision-bench/old-page.md")
        active_child = self._create_file("vision-bench/new-page.md")
        previously_tracked = {parent_index, orphan_child, active_child}
        synced_files = {parent_index, active_child}  # old-page.md만 Notion에서 삭제됨

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert not os.path.exists(orphan_child), "서브디렉토리 내부 orphan 파일이 남아 있음"
        assert os.path.exists(active_child), "동기화된 자식 파일이 삭제됨"
        assert os.path.exists(parent_index), "부모 index.md가 삭제됨"

    def test_manual_file_inside_subdir_preserved(self):
        """서브디렉토리 내부의 수동 작성 파일(sync map에 없음)은 삭제되지 않음."""
        parent_index = self._create_file("vision-bench/index.md")
        manual_child = self._create_file("vision-bench/manual.md")
        previously_tracked = {parent_index}  # manual.md는 sync가 만든 게 아님
        synced_files = {parent_index}

        with patch.object(n, "SAVE_DIR", self.tmpdir):
            n.remove_orphans(synced_files, previously_tracked)

        assert os.path.exists(manual_child), "서브디렉토리 내부 수동 파일이 삭제됨"


# ── TC-5: last_edited 기반 스킵 ───────────────────────────────────────────────

class TestSaveDocPageSkip:

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_page(self, page_id: str, title: str, last_edited: str) -> dict:
        return {
            "id": page_id,
            "last_edited_time": last_edited,
            "properties": {
                "이름": {
                    "type": "title",
                    "title": [{"plain_text": title}],
                }
            },
        }

    def _content_hash(self, content: str) -> str:
        return hashlib.sha256(content.encode()).hexdigest()

    def _write_md(self, filename: str, content: str) -> str:
        path = os.path.join(self.tmpdir, filename)
        Path(path).write_text(content, encoding="utf-8")
        return path

    def test_skip_when_last_edited_unchanged(self):
        """last_edited, 파일경로, 순서, 해시 모두 동일 → 파일 write 없음."""
        last_edited = "2026-05-27T10:00:00.000Z"
        slug = "테스트"
        filename = os.path.join(self.tmpdir, f"{slug}.md")
        content = "---\ntitle: 테스트\nsidebar_position: 1\nslug: '1'\n---\n\n## 내용\n"
        self._write_md(f"{slug}.md", content)
        content_hash = self._content_hash(content)

        existing_map = {
            "page-1": {
                "file": filename,
                "last_edited": last_edited,
                "content_hash": content_hash,
                "order": 1,
                "parent_id": None,
            }
        }

        page = self._make_page("page-1", "테스트", last_edited)

        written_files = []
        original_open = open

        def tracking_open(path, mode="r", **kwargs):
            if "w" in mode and self.tmpdir in str(path):
                written_files.append(path)
            return original_open(path, mode, **kwargs)

        with patch.object(n, "SAVE_DIR", self.tmpdir), \
             patch.object(n, "NOTION_PROPERTY_TITLE", "이름"), \
             patch("builtins.open", side_effect=tracking_open):
            n.save_doc_page(page, 1, existing_map)

        assert written_files == [], f"불필요한 파일 write 발생: {written_files}"

    def test_write_when_last_edited_changed(self):
        """last_edited가 달라졌으면 파일을 덮어씀."""
        old_last_edited = "2026-05-27T09:00:00.000Z"
        new_last_edited = "2026-05-27T10:00:00.000Z"
        slug = "테스트"
        filename = os.path.join(self.tmpdir, f"{slug}.md")
        content = "---\ntitle: 테스트\nsidebar_position: 1\nslug: '1'\n---\n\n## 내용\n"
        self._write_md(f"{slug}.md", content)

        existing_map = {
            "page-1": {
                "file": filename,
                "last_edited": old_last_edited,  # 오래된 시각
                "content_hash": self._content_hash(content),
                "order": 1,
                "parent_id": None,
            }
        }

        page = self._make_page("page-1", "테스트", new_last_edited)

        written_files = []
        original_open = open

        def tracking_open(path, mode="r", **kwargs):
            if "w" in mode and self.tmpdir in str(path):
                written_files.append(str(path))
            return original_open(path, mode, **kwargs)

        def fake_get_blocks(page_id):
            return []

        with patch.object(n, "SAVE_DIR", self.tmpdir), \
             patch.object(n, "NOTION_PROPERTY_TITLE", "이름"), \
             patch.object(n, "get_page_blocks", side_effect=fake_get_blocks), \
             patch.object(n, "blocks_to_markdown", return_value=""), \
             patch("builtins.open", side_effect=tracking_open):
            n.save_doc_page(page, 1, existing_map)

        assert any(slug in f for f in written_files), \
            f"last_edited 변경 후 파일 write 없음 (written: {written_files})"


# ── TC-6: HTML 엔티티 이중 인코딩 복원 ───────────────────────────────────────

class TestHtmlEntityDecode:
    """Notion API가 &amp;gt; / &amp;lt; 형태로 이중 인코딩해 반환할 때
    extract_text_from_rich_text가 온전히 복원하는지 검증."""

    def _rt(self, plain: str, code: bool = False) -> list:
        return [{"plain_text": plain, "annotations": {"code": code, "bold": False, "italic": False, "strikethrough": False}, "href": None}]

    def test_single_encoded_gt_decoded(self):
        """`&gt;` (단일 인코딩) → `>`"""
        result = n.extract_text_from_rich_text(self._rt("&gt;=1.0"))
        assert result == ">=1.0"

    def test_double_encoded_gt_decoded(self):
        """`&amp;gt;` (이중 인코딩) → `>` — 현재 버그 재현."""
        result = n.extract_text_from_rich_text(self._rt("&amp;gt;=1.0"))
        assert result == ">=1.0"

    def test_double_encoded_lt_decoded(self):
        """`&amp;lt;` (이중 인코딩) → `<`"""
        result = n.extract_text_from_rich_text(self._rt("&amp;lt;3.12"))
        assert result == "<3.12"

    def test_mixed_double_encoded(self):
        """`&amp;gt;=2.4,&amp;lt;2.9` → `>=2.4,<2.9`"""
        result = n.extract_text_from_rich_text(self._rt("&amp;gt;=2.4,&amp;lt;2.9"))
        assert result == ">=2.4,<2.9"

    def test_inline_code_double_encoded(self):
        """인라인 코드 스팬 내부도 이중 인코딩 복원."""
        result = n.extract_text_from_rich_text(self._rt("&amp;gt;=1.0", code=True))
        assert result == "`>=1.0`"

    def test_plain_text_unchanged(self):
        """이미 올바른 텍스트는 변경 없음."""
        result = n.extract_text_from_rich_text(self._rt(">=1.0"))
        assert result == ">=1.0"


# ── TC-7: _rich_text_to_html HTML 테이블 엔티티 이중 인코딩 복원 ──────────────

class TestHtmlEntityHtmlTable:
    """HTML 테이블 경로(_rich_text_to_html)에서 Notion이 &amp;gt; / &amp;lt; 형태로
    이중 인코딩해 반환할 때 렌더링 가능한 HTML로 올바르게 변환하는지 검증."""

    def _rt(self, plain: str, code: bool = False) -> list:
        return [{"plain_text": plain, "annotations": {"code": code, "bold": False, "italic": False, "strikethrough": False}, "href": None}]

    def test_single_encoded_gt_in_html_table(self):
        """`&gt;` (단일 인코딩) → HTML에서 `>` 로 렌더링 가능한 `&gt;` 출력."""
        result = n._rich_text_to_html(self._rt("&gt;=1.0"))
        assert result == "&gt;=1.0"

    def test_double_encoded_gt_in_html_table(self):
        """`&amp;gt;` (이중 인코딩) → 루프 unescape 후 `&gt;` 출력 (not `&amp;gt;`)."""
        result = n._rich_text_to_html(self._rt("&amp;gt;=1.0"))
        assert result == "&gt;=1.0"

    def test_double_encoded_lt_in_html_table(self):
        """`&amp;lt;2.9` → `&lt;2.9`"""
        result = n._rich_text_to_html(self._rt("&amp;lt;2.9"))
        assert result == "&lt;2.9"

    def test_mixed_double_encoded_in_html_table(self):
        """`&amp;gt;=2.4,&amp;lt;2.9` → `&gt;=2.4,&lt;2.9`"""
        result = n._rich_text_to_html(self._rt("&amp;gt;=2.4,&amp;lt;2.9"))
        assert result == "&gt;=2.4,&lt;2.9"

    def test_code_span_double_encoded(self):
        """인라인 코드 내 이중 인코딩 → `<code>&gt;=1.0</code>`"""
        result = n._rich_text_to_html(self._rt("&amp;gt;=1.0", code=True))
        assert result == "<code>&gt;=1.0</code>"

    def test_plain_text_unchanged_in_html_table(self):
        """이미 올바른 텍스트는 변경 없음."""
        result = n._rich_text_to_html(self._rt(">=1.0"))
        assert result == "&gt;=1.0"


# ── TC-8: callout → Docusaurus 어드모니션 변환 (Notion 배경색 기준) ────────────

class TestCalloutAdmonition:
    """callout 블록이 Notion 배경색에 맞는 어드모니션 타입으로 변환되는지 검증.
    레이블(팁/경고 등)은 CSS로 숨기고 색상 배경만 유지."""

    def _block(self, color: str, text: str, emoji: str = "⚡") -> dict:
        return {
            "type": "callout",
            "callout": {
                "rich_text": [{"plain_text": text, "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False}, "href": None}],
                "icon": {"type": "emoji", "emoji": emoji},
                "color": color,
            },
            "has_children": False,
        }

    def _render(self, block: dict) -> str:
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_green_background(self):
        """초록색 배경 → :::tip"""
        result = self._render(self._block("green_background", "한 번에 실행"))
        assert result.startswith(":::tip\n")

    def test_blue_background(self):
        """파란색 배경 → :::info"""
        result = self._render(self._block("blue_background", "안내"))
        assert result.startswith(":::info\n")

    def test_purple_background(self):
        """보라색 배경 → :::info"""
        result = self._render(self._block("purple_background", "보라"))
        assert result.startswith(":::info\n")

    def test_yellow_background(self):
        """노란색 배경 → :::warning"""
        result = self._render(self._block("yellow_background", "주의"))
        assert result.startswith(":::warning\n")

    def test_orange_background(self):
        """주황색 배경 → :::warning"""
        result = self._render(self._block("orange_background", "주황 주의"))
        assert result.startswith(":::warning\n")

    def test_red_background(self):
        """빨간색 배경 → :::caution"""
        result = self._render(self._block("red_background", "경고"))
        assert result.startswith(":::caution\n")

    def test_pink_background(self):
        """분홍색 배경 → :::caution"""
        result = self._render(self._block("pink_background", "분홍 경고"))
        assert result.startswith(":::caution\n")

    def test_gray_background(self):
        """회색 배경 → :::note"""
        result = self._render(self._block("gray_background", "메모"))
        assert result.startswith(":::note\n")

    def test_default_color(self):
        """기본 배경(color 없음) → :::note"""
        block = {
            "type": "callout",
            "callout": {
                "rich_text": [{"plain_text": "기본", "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False}, "href": None}],
                "icon": {},
            },
            "has_children": False,
        }
        result = self._render(block)
        assert result.startswith(":::note\n")

    def test_emoji_preserved_in_content(self):
        """이모지는 color와 무관하게 콘텐츠 앞에 유지"""
        result = self._render(self._block("green_background", "내용", "🚀"))
        assert "🚀 내용" in result


# ── TC-9: quote → Markdown blockquote 변환 ───────────────────────────────────

class TestQuoteBlockquote:
    """quote 블록이 표준 Markdown blockquote(>)로 변환되는지 검증."""

    def _block(self, text: str) -> dict:
        return {
            "type": "quote",
            "quote": {
                "rich_text": [{"plain_text": text, "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False}, "href": None}],
            },
            "has_children": False,
        }

    def _render(self, block: dict) -> str:
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_quote_uses_blockquote(self):
        """quote → > 마크다운 blockquote"""
        result = self._render(self._block("인용 내용"))
        assert result.startswith("> ")
        assert "인용 내용" in result

    def test_quote_not_admonition(self):
        """quote는 ::: 어드모니션이 아님"""
        result = self._render(self._block("인용 내용"))
        assert ":::" not in result

# ── TC-10: 멀티라인 인라인 코드 → fenced code block 변환 ──────────────────────

class TestMultilineInlineCodeToFenced:
    """paragraph 블록에서 단일 멀티라인 인라인 코드가 fenced code block으로 변환되는지 검증."""

    def _block(self, text: str, code: bool = True) -> dict:
        return {
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"plain_text": text, "annotations": {"code": code, "bold": False, "italic": False, "strikethrough": False}, "href": None}],
            },
            "has_children": False,
        }

    def _render(self, block: dict) -> str:
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_multiline_code_becomes_fenced(self):
        """멀티라인 인라인 코드 → ``` fenced block"""
        result = self._render(self._block("line1\nline2\nline3"))
        assert result.startswith("```\n")
        assert "line1\nline2\nline3" in result
        assert result.strip().endswith("```")

    def test_single_line_code_stays_inline(self):
        """단일 줄 인라인 코드 → 그대로 인라인 코드"""
        result = self._render(self._block("single line"))
        assert "`single line`" in result
        assert "```" not in result

    def test_flowchart_pattern(self):
        """파이프라인 플로우차트 패턴 → fenced block으로 변환"""
        flowchart = "원본 wav\n   │\n   ▼\n[1] denoise\n   ↳ output/"
        result = self._render(self._block(flowchart))
        assert result.startswith("```\n")
        assert "원본 wav" in result
        assert "│" in result


# ── TC-11: Notion 페이지 링크 → 내부 docs URL 변환 ───────────────────────────

class TestNotionPageLinkConversion:
    """_build_page_link_map / _resolve_notion_href / extract_text_from_rich_text
    연동으로 Notion 페이지 링크가 내부 docs 경로로 변환되는지 검증."""

    def setup_method(self):
        n._page_id_to_internal_url.clear()

    def teardown_method(self):
        n._page_id_to_internal_url.clear()

    def _make_sync_map(self):
        return {
            "368e15b4-0359-81cb-9b9b-d555dbfd19e3": {
                "file": "docs/poc/vision-bench/1편-...md",
                "last_edited": "2026-06-01T00:00:00.000Z",
                "content_hash": "abc",
                "order": 1,
                "parent_id": "vision-bench",
            },
            "365e15b4-0359-804b-87c8-f1acee149564": {  # 인덱스 페이지 — parent_id 없음
                "file": "docs/poc/vision-bench/index.md",
                "last_edited": "2026-06-01T00:00:00.000Z",
                "content_hash": "def",
                "order": 2,
                "parent_id": None,
            },
        }

    def test_build_page_link_map_child_page(self):
        """자식 페이지(parent_id 있음)는 /save_dir/parent/order 경로로 매핑."""
        with patch.object(n, "SAVE_DIR", "docs/poc"):
            n._build_page_link_map(self._make_sync_map())
        assert n._page_id_to_internal_url["368e15b4-0359-81cb-9b9b-d555dbfd19e3"] == "/docs/poc/vision-bench/1"

    def test_build_page_link_map_index_page_skipped(self):
        """parent_id 가 None 인 인덱스 페이지는 매핑에 포함하지 않음."""
        with patch.object(n, "SAVE_DIR", "docs/poc"):
            n._build_page_link_map(self._make_sync_map())
        assert "365e15b4-0359-804b-87c8-f1acee149564" not in n._page_id_to_internal_url

    def test_resolve_notion_href_known_page(self):
        """Notion 페이지 URL → 내부 경로 변환."""
        n._page_id_to_internal_url["368e15b4-0359-81cb-9b9b-d555dbfd19e3"] = "/docs/poc/vision-bench/1"
        result = n._resolve_notion_href("https://www.notion.so/368e15b4035981cb9b9bd555dbfd19e3")
        assert result == "/docs/poc/vision-bench/1"

    def test_resolve_notion_href_unknown_page_returns_original(self):
        """매핑에 없는 Notion URL은 그대로 반환."""
        result = n._resolve_notion_href("https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        assert result == "https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

    def test_resolve_non_notion_href_unchanged(self):
        """Notion URL 이 아닌 링크는 변환하지 않음."""
        result = n._resolve_notion_href("https://github.com/example")
        assert result == "https://github.com/example"

    def test_extract_text_converts_notion_link(self):
        """extract_text_from_rich_text 가 Notion href 를 내부 경로로 변환."""
        n._page_id_to_internal_url["368e15b4-0359-81cb-9b9b-d555dbfd19e3"] = "/docs/poc/vision-bench/1"
        rt = [{"plain_text": "1편 문서", "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False},
                "href": "https://www.notion.so/368e15b4035981cb9b9bd555dbfd19e3"}]
        result = n.extract_text_from_rich_text(rt)
        assert result == "[1편 문서](/docs/poc/vision-bench/1)"

    def test_extract_text_unknown_notion_link_kept(self):
        """매핑에 없는 Notion 링크는 원본 URL 유지."""
        rt = [{"plain_text": "외부 페이지", "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False},
                "href": "https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]
        result = n.extract_text_from_rich_text(rt)
        assert result == "[외부 페이지](https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa)"


# ── TC-12: 테이블 has_column_header / has_row_header 반영 ─────────────────────

def _make_table_block(has_column_header, has_row_header, rows):
    """rows: [["셀1", "셀2"], ...] 형태의 문자열 리스트."""
    def _rt(text):
        return [{"plain_text": text, "href": None,
                 "annotations": {"bold": False, "italic": False, "strikethrough": False,
                                 "underline": False, "code": False, "color": "default"}}]
    children = [
        {"type": "table_row", "table_row": {"cells": [_rt(c) for c in row]}}
        for row in rows
    ]
    return (
        {"type": "table", "table": {"has_column_header": has_column_header,
                                    "has_row_header": has_row_header}},
        children,
    )


class TestTableHeaders:

    def _render(self, has_col, has_row, rows):
        block, children = _make_table_block(has_col, has_row, rows)
        block["_children"] = children
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_column_header_only_uses_plain_markdown(self):
        """has_column_header=True만 있을 때 → plain markdown (| --- | 구분자)."""
        out = self._render(True, False, [["헤더A", "헤더B"], ["값1", "값2"]])
        assert "<table>" not in out
        assert "| --- |" in out
        assert "| 헤더A | 헤더B |" in out

    def test_row_header_only_first_col_is_th(self):
        """has_row_header=True → 1열만 <th>, 나머지 <td>."""
        out = self._render(False, True, [["레이블1", "값1"], ["레이블2", "값2"]])
        assert "<th>" in out
        # 두 번째 열은 td
        assert "<td>" in out
        # thead 없음 (열 헤더가 없으므로)
        assert "<thead>" not in out

    def test_both_headers(self):
        """has_column_header=True, has_row_header=True → 1행+1열 모두 <th>."""
        out = self._render(True, True, [["구분", "A", "B"], ["X", "1", "2"]])
        assert "<thead>" in out
        assert "<th>" in out
        assert "<td>" in out

    def test_no_header_plain_markdown(self):
        """헤더 없고 색 없으면 plain markdown."""
        out = self._render(False, False, [["a", "b"], ["c", "d"]])
        assert "<table>" not in out
        assert "| a | b |" in out

    def test_pipe_in_cell_forces_html(self):
        """셀 내용에 | 포함 시 HTML 테이블로 전환 — markdown 테이블 파싱 깨짐 방지."""
        out = self._render(True, False, [["단계", "명령"], ["evaluate", ".venv/bin/python evaluate.py [whisper|qwen|all]"]])
        assert "<table>" in out
        assert "whisper|qwen|all" in out
        # markdown 파이프 구분자로 쪼개지지 않음
        assert "| .venv" not in out


# ── TC-13: Shift+Enter (단락 내 줄바꿈) ──────────────────────────────────────

def _make_paragraph_block(text: str):
    """plain_text로 paragraph 블록 생성. \n은 Shift+Enter를 시뮬레이션."""
    return {
        "type": "paragraph",
        "paragraph": {
            "rich_text": [{"plain_text": text, "href": None,
                           "annotations": {"bold": False, "italic": False,
                                           "strikethrough": False, "underline": False,
                                           "code": False, "color": "default"}}]
        },
        "_children": [],
    }


class TestShiftEnterLineBreak:
    def _render(self, text):
        block = _make_paragraph_block(text)
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_shift_enter_becomes_hard_break(self):
        """Shift+Enter(\n) → CommonMark hard line break (두 스페이스 + \n)."""
        out = self._render("첫 줄\n둘째 줄")
        assert "첫 줄  \n둘째 줄" in out

    def test_plain_paragraph_no_break(self):
        """일반 단락은 변환 없음."""
        out = self._render("일반 텍스트")
        assert "일반 텍스트\n\n" == out

    def test_multiple_shift_enters(self):
        """여러 Shift+Enter가 모두 hard break으로 변환."""
        out = self._render("A\nB\nC")
        assert "A  \nB  \nC" in out


# ── 이미지 재다운로드: Notion 이미지 교체 시 같은 index 파일 덮어쓰기 ──────────

class TestDownloadImageRedownload:
    """Notion에서 이미지를 교체하면 URL은 바뀌지만 img-NN 파일명은 동일하다.
    파일이 존재해도 새 내용이면 덮어써야 stale 이미지가 남지 않는다."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self._orig = n.STATIC_IMG_DIR
        n.STATIC_IMG_DIR = self.tmpdir

    def teardown_method(self):
        n.STATIC_IMG_DIR = self._orig
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _mock_response(self, content):
        m = MagicMock()
        m.content = content
        m.raise_for_status = lambda: None
        return m

    def _prewrite(self, content):
        save_dir = os.path.join(self.tmpdir, "blog", "x")
        os.makedirs(save_dir, exist_ok=True)
        path = os.path.join(save_dir, "img-00.png")
        with open(path, "wb") as f:
            f.write(content)
        return path

    @patch.object(n, "requests")
    def test_overwrites_when_content_changed(self, mock_requests):
        path = self._prewrite(b"OLD-IMAGE")
        mock_requests.get.return_value = self._mock_response(b"NEW-IMAGE")
        n.download_image("https://notion/new.png", "blog/x", 0)
        with open(path, "rb") as f:
            assert f.read() == b"NEW-IMAGE"

    @patch.object(n, "requests")
    def test_no_rewrite_when_identical(self, mock_requests):
        # 내용 동일 시 재기록하지 않아 git churn 방지 (mtime 유지)
        path = self._prewrite(b"SAME-IMAGE")
        os.utime(path, (1_000_000, 1_000_000))
        mock_requests.get.return_value = self._mock_response(b"SAME-IMAGE")
        n.download_image("https://notion/x.png", "blog/x", 0)
        assert os.path.getmtime(path) == 1_000_000
        with open(path, "rb") as f:
            assert f.read() == b"SAME-IMAGE"


# ── 리스트 항목의 이미지 자식은 최상위(전체 폭)로 hoist ──────────────────────

class TestListItemImageHoisting:
    """Notion에서 이미지가 불릿/번호 항목의 자식으로 들어가면 들여쓰기 없이
    최상위 블록(전체 폭)으로 렌더되어야 한다. 텍스트 자식은 기존대로 들여쓰기 유지."""

    def _rt(self, text):
        return [{"plain_text": text, "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False}, "href": None}]

    def _image_child(self, url="https://notion/x.png"):
        return {"type": "image", "id": "img-1", "image": {"file": {"url": url}}, "has_children": False}

    def _list_block(self, b_type, text, children):
        return {"type": b_type, b_type: {"rich_text": self._rt(text)}, "_children": children, "has_children": bool(children)}

    @patch.object(n, "download_image", return_value="/img/blog/x/img-00.png")
    def test_bulleted_image_child_hoisted(self, _dl):
        block = self._list_block("bulleted_list_item", "서버에 나타난다", [self._image_child()])
        out = n.block_to_markdown(block, "blog/x", [0])
        img_line = next(l for l in out.splitlines() if "![image]" in l)
        assert img_line == "![image](/img/blog/x/img-00.png)", f"이미지가 들여쓰기됨: {img_line!r}"
        assert "- 서버에 나타난다\n\n![image](/img/blog/x/img-00.png)" in out

    @patch.object(n, "download_image", return_value="/img/blog/x/img-00.png")
    def test_numbered_image_child_hoisted(self, _dl):
        block = self._list_block("numbered_list_item", "결과", [self._image_child()])
        out = n.block_to_markdown(block, "blog/x", [0], 3)
        img_line = next(l for l in out.splitlines() if "![image]" in l)
        assert img_line == "![image](/img/blog/x/img-00.png)", f"이미지가 들여쓰기됨: {img_line!r}"
        assert "3. 결과\n\n![image](/img/blog/x/img-00.png)" in out

    def test_non_image_child_still_indented(self):
        # 회귀: 텍스트 자식(중첩 불릿)은 여전히 2칸 들여쓰기 유지
        child = self._list_block("bulleted_list_item", "중첩 항목", [])
        block = self._list_block("bulleted_list_item", "부모", [child])
        out = n.block_to_markdown(block, "blog/x", [0])
        assert "  - 중첩 항목" in out

    @patch.object(n, "download_image", return_value="/img/blog/x/img-00.png")
    def test_image_counter_increments(self, _dl):
        block = self._list_block("bulleted_list_item", "설명", [self._image_child()])
        counter = [5]
        n.block_to_markdown(block, "blog/x", counter)
        assert counter[0] == 6


# ── 빈 불릿이 setext 제목 밑줄로 읽히지 않게 ──────────────────────────────────

class TestEmptyBulletNotSetextUnderline:
    """Notion 의 빈 불릿이 '  - ' 로 나가면 바로 윗줄(부모 항목 텍스트)이 h2 로 렌더된다
    (실제 사례: 성과 > 오픈소스 기여의 'Pillow · exif_transpose()…' 항목)."""

    def _rt(self, text):
        return [{"plain_text": text, "annotations": {"code": False, "bold": False, "italic": False, "strikethrough": False}, "href": None}] if text else []

    def _bullet(self, text, children=()):
        return {"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": self._rt(text)},
                "_children": list(children), "has_children": bool(children)}

    def test_empty_leaf_child_dropped(self):
        out = n.block_to_markdown(self._bullet("부모", [self._bullet("")]), "docs/x", [0])
        assert not re.search(r"^\s*-\s*$", out, re.M), f"빈 불릿 줄이 남음: {out!r}"
        assert "- 부모" in out

    def test_empty_bullet_with_children_keeps_marker(self):
        out = n.block_to_markdown(self._bullet("부모", [self._bullet("", [self._bullet("손자")])]), "docs/x", [0])
        assert not re.search(r"^\s*-\s*$", out, re.M), f"빈 불릿 줄이 남음: {out!r}"
        assert "  - &nbsp;" in out and "    - 손자" in out


# ── TC-14: toggle summary 인라인 마크다운 → HTML 변환 ──────────────────────────

class TestToggleSummaryInlineMarkdown:
    """toggle summary 안의 bold·italic·code가 HTML 태그로 변환되는지 검증."""

    def _block(self, summary_rich_text: list) -> dict:
        return {
            "type": "toggle",
            "toggle": {"rich_text": summary_rich_text},
            "_children": [
                {
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"plain_text": "내용", "href": None,
                                   "annotations": {"bold": False, "italic": False,
                                                   "strikethrough": False, "underline": False,
                                                   "code": False, "color": "default"}}]},
                    "_children": [],
                }
            ],
        }

    def _render(self, block: dict) -> str:
        def child_fn():
            return "내용\n\n"
        return n.block_to_markdown(block, child_fn, lambda: 1)

    def test_code_in_summary(self):
        """summary 안 code annotation → <code>태그"""
        rt = [
            {"plain_text": "요약 코드 (", "href": None,
             "annotations": {"bold": False, "italic": False, "strikethrough": False,
                             "underline": False, "code": False, "color": "default"}},
            {"plain_text": "batch.py", "href": None,
             "annotations": {"bold": False, "italic": False, "strikethrough": False,
                             "underline": False, "code": True, "color": "default"}},
            {"plain_text": " 핵심부)", "href": None,
             "annotations": {"bold": False, "italic": False, "strikethrough": False,
                             "underline": False, "code": False, "color": "default"}},
        ]
        result = self._render(self._block(rt))
        assert "<code>batch.py</code>" in result
        assert "`batch.py`" not in result


# ── TC-15: child_page · link_to_page 블록 → Notion URL 링크 렌더링 ─────────────

class TestChildPageBlock:
    def _render(self, block):
        return n.block_to_markdown(block, lambda: "", lambda: 1)

    def test_child_page_renders_link(self):
        block = {
            "type": "child_page",
            "id": "12345678-abcd-ef01-2345-6789abcdef01",
            "child_page": {"title": "use_audio_in_video 버그 분석"},
        }
        result = self._render(block)
        assert "[use_audio_in_video 버그 분석](https://www.notion.so/12345678abcdef0123456789abcdef01)" in result

    def test_child_page_empty_title(self):
        block = {
            "type": "child_page",
            "id": "aaaabbbb-cccc-dddd-eeee-ffffaaaabbbb",
            "child_page": {"title": ""},
        }
        result = self._render(block)
        assert result == ""

    def test_link_to_page_renders_link(self):
        block = {
            "type": "link_to_page",
            "id": "00001111-2222-3333-4444-555566667777",
            "link_to_page": {"type": "page_id", "page_id": "00001111-2222-3333-4444-555566667777"},
        }
        result = self._render(block)
        assert "https://www.notion.so/00001111222233334444555566667777" in result
        assert "`batch.py`" not in result

    def test_bookmark_url_only(self):
        block = {
            "type": "bookmark",
            "id": "aabbccdd-0000-0000-0000-000000000000",
            "bookmark": {"url": "https://github.com/vllm-project/vllm/pull/46708", "caption": []},
        }
        result = self._render(block)
        assert "[https://github.com/vllm-project/vllm/pull/46708](https://github.com/vllm-project/vllm/pull/46708)" in result

    def test_bookmark_with_caption(self):
        block = {
            "type": "bookmark",
            "id": "aabbccdd-0000-0000-0000-000000000001",
            "bookmark": {
                "url": "https://github.com/vllm-project/vllm/pull/46708",
                "caption": [{"type": "text", "text": {"content": "PR #46708"}, "plain_text": "PR #46708", "annotations": {"bold": False, "italic": False, "strikethrough": False, "underline": False, "code": False, "color": "default"}}],
            },
        }
        result = self._render(block)
        assert "[PR #46708](https://github.com/vllm-project/vllm/pull/46708)" in result

    def test_bookmark_empty_url(self):
        block = {
            "type": "bookmark",
            "id": "aabbccdd-0000-0000-0000-000000000002",
            "bookmark": {"url": "", "caption": []},
        }
        result = self._render(block)
        assert result == ""

    def test_link_preview(self):
        block = {
            "type": "link_preview",
            "id": "aabbccdd-0000-0000-0000-000000000003",
            "link_preview": {"url": "https://github.com/vllm-project/vllm/pull/46708"},
        }
        result = self._render(block)
        assert "[https://github.com/vllm-project/vllm/pull/46708](https://github.com/vllm-project/vllm/pull/46708)" in result

    def test_link_preview_empty_url(self):
        block = {
            "type": "link_preview",
            "id": "aabbccdd-0000-0000-0000-000000000004",
            "link_preview": {"url": ""},
        }
        result = self._render(block)
        assert result == ""


# ── 블로그 truncate 마커 배치 (_insert_truncate_marker) ──────────────────────

class TestInsertTruncateMarker:
    """BLOG_MODE excerpt 경계용 <!--truncate--> 삽입 규칙.

    규칙: 선행 제목(#...)은 excerpt에 남기고, 첫 실제 콘텐츠 블록 뒤에 삽입.
    """

    def _split(self, body):
        result = n._insert_truncate_marker(body)
        assert result.count("<!--truncate-->") == 1
        excerpt, rest = result.split("<!--truncate-->", 1)
        return excerpt, rest

    def test_leading_heading_then_paragraph(self):
        # 05번 글 케이스: 빈 제목 뒤 첫 문단이 excerpt에 포함되어야 함
        body = "### **개요**\n\n개발 과정에서 달마다 글을 작성하기로 했다.\n\n다음 문단.\n"
        excerpt, rest = self._split(body)
        assert "### **개요**" in excerpt
        assert "개발 과정에서 달마다 글을 작성하기로 했다." in excerpt
        assert "다음 문단." not in excerpt
        assert "다음 문단." in rest

    def test_leading_list_block(self):
        # 06번 글 케이스: 선행 제목 없이 불릿 리스트가 첫 콘텐츠 → 리스트 전체가 excerpt
        body = "- 프로젝트 소개\n- Qwen3.6 VLM 적용기\n\n### 프로젝트 소개\n본문\n"
        excerpt, rest = self._split(body)
        assert "- 프로젝트 소개" in excerpt
        assert "- Qwen3.6 VLM 적용기" in excerpt
        assert "### 프로젝트 소개" not in excerpt
        assert "### 프로젝트 소개" in rest

    def test_multiple_leading_headings(self):
        body = "# 제목\n\n## 소제목\n\n첫 문단.\n\n둘째 문단.\n"
        excerpt, rest = self._split(body)
        assert "# 제목" in excerpt
        assert "## 소제목" in excerpt
        assert "첫 문단." in excerpt
        assert "둘째 문단." not in excerpt

    def test_paragraph_first_no_heading(self):
        body = "첫 문단.\n\n둘째 문단.\n"
        excerpt, rest = self._split(body)
        assert "첫 문단." in excerpt
        assert "둘째 문단." not in excerpt

    def test_image_as_first_content_block(self):
        body = "### 개요\n\n![image](/img/x.png)\n\n본문 텍스트.\n"
        excerpt, rest = self._split(body)
        assert "### 개요" in excerpt
        assert "![image](/img/x.png)" in excerpt
        assert "본문 텍스트." not in excerpt

    def test_leading_divider_skipped(self):
        # 제목 바로 뒤 구분선(---)은 콘텐츠로 취급하지 않고, 그 뒤 첫 문단이 excerpt에 포함
        body = "### **개요**\n\n---\n\n개발 과정에서 달마다 글을 작성하기로 했다.\n\n다음 문단.\n"
        excerpt, rest = self._split(body)
        assert "개발 과정에서 달마다 글을 작성하기로 했다." in excerpt
        assert "다음 문단." not in excerpt

    def test_divider_not_treated_as_boundary(self):
        # section-break 구분선이 첫 문단보다 뒤에 있으면 excerpt는 첫 문단까지만
        body = "### 개요\n\n첫 문단.\n\n---\n\n### 다음 섹션\n내용\n"
        excerpt, rest = self._split(body)
        assert "첫 문단." in excerpt
        assert "다음 섹션" not in excerpt

    def test_already_has_truncate_unchanged(self):
        body = "### 개요\n\n<!--truncate-->\n\n본문\n"
        assert n._insert_truncate_marker(body) == body

    def test_only_headings_no_content(self):
        # 콘텐츠 블록이 없으면 마커 삽입하지 않음
        body = "### 개요\n\n### 다른 제목\n"
        result = n._insert_truncate_marker(body)
        assert "<!--truncate-->" not in result
        assert result == body


# ── TC-12: 블로그 정렬용 date 인코딩 (제목 접두번호 → 하루 안 시각) ──────────────

class TestBlogSortDate:
    """blog_sort_date: 실제 날짜(일)는 보존하고 제목 접두번호를 하루 안의
    시각으로 인코딩해, 같은 날짜 글도 접두번호 순으로 정렬되게 한다.
    (sortPosts: 'ascending' 과 함께 05→12 오름차순 정렬을 만든다)"""

    def test_higher_prefix_maps_to_later_time_same_day(self):
        """같은 날짜: 접두번호 클수록 늦은 시각 → 오름차순 정렬 시 아래로."""
        d08 = n.blog_sort_date("2026-07-14", "08_모아보기 서비스 구현기 1건")
        d12 = n.blog_sort_date("2026-07-14", "12_향후 로드맵 및 지속 기여 계획 공유 1건")
        assert d12 > d08

    def test_calendar_day_preserved(self):
        """표시용 날짜(일)는 실제 값 그대로 유지 (TZ 이동 없이 정오 기준)."""
        d = n.blog_sort_date("2026-06-22", "05_기술 블로그 개설")
        assert d[:10] == "2026-06-22"

    def test_exact_encoding_format(self):
        """정오(12:00) 기준 + 접두번호 분 → 08_ → 12:08:00."""
        assert n.blog_sort_date("2026-07-14", "08_숏폼 자동 생성") == "2026-07-14T12:08:00"
        assert n.blog_sort_date("2026-07-14", "12_과제 성과 종합 정리") == "2026-07-14T12:12:00"

    def test_numeric_slug_overrides_prefix(self):
        """숫자 slug 가 있으면 제목 접두번호 대신 slug 순으로 정렬된다."""
        d12 = n.blog_sort_date("2026-07-14", "DB 스키마 공개", 12, "12")
        d13 = n.blog_sort_date("2026-07-14", "10_SBSi 실증 테스트 사례 공유 1건", 13, "13")
        d15 = n.blog_sort_date("2026-07-14", "오픈 소스 기여 종합 가이드 1건", 15, "15")
        d16 = n.blog_sort_date("2026-07-14", "11_테스트 케이스 작성 1건", 16, "16")
        assert d12 == "2026-07-14T12:12:00"
        assert d12 < d13 < d15 < d16

    def test_non_numeric_slug_falls_back_to_prefix(self):
        """숫자가 아닌 slug 는 기존 규칙(접두번호 분 + 생성 순서 초)을 따른다."""
        assert n.blog_sort_date("2026-07-14", "08_숏폼 자동 생성", 3, "my-post") == "2026-07-14T12:08:03"

    def test_leading_zero_prefix_parsed(self):
        """접두번호 05 → 정수 5로 파싱 (12:05)."""
        assert n.blog_sort_date("2026-06-22", "05_기술 블로그 개설") == "2026-06-22T12:05:00"

    def test_missing_prefix_defaults_to_noon(self):
        """접두번호 없는 제목 → 12:00:00 기본값."""
        assert n.blog_sort_date("2026-07-14", "제목없음") == "2026-07-14T12:00:00"

    def test_same_day_ties_follow_notion_order(self):
        """접두번호가 같거나 없는 같은 날짜 글 → Notion 생성 순서(order)대로 정렬."""
        d1 = n.blog_sort_date("2026-07-14", "숏폼 자동 생성 파이프라인 해설_1", 17)
        d2 = n.blog_sort_date("2026-07-14", "숏폼 자동 생성 파이프라인 해설_2", 18)
        assert d1 < d2
        assert d1 == "2026-07-14T12:00:17"

    def test_prefix_still_wins_over_order(self):
        """접두번호가 다르면 order 와 무관하게 접두번호 순."""
        assert (n.blog_sort_date("2026-07-14", "09_DB 스키마 공개", 12)
                < n.blog_sort_date("2026-07-14", "12_과제 성과 종합 정리 1건", 7))

    def test_order_capped_within_minute(self):
        """order 가 60 이상이어도 초 자리를 넘기지 않는다 (다음 접두번호 분을 침범하지 않음)."""
        assert n.blog_sort_date("2026-07-14", "제목없음", 75) == "2026-07-14T12:00:59"

    def test_leading_number_without_underscore_is_not_prefix(self):
        """'2026년 …' 처럼 숫자로 시작해도 'NN_' 형태가 아니면 접두번호로 보지 않는다."""
        assert n.blog_sort_date("2026-07-14", "2026년 회고") == "2026-07-14T12:00:00"


class TestPartialCellBackground:
    """표 칸의 일부 글자만 배경색이면 그 글자에만 색을 입힌다.
    칸 전체를 칠하는 것은 칸의 모든 글자가 같은 배경색일 때뿐이다
    (실제 사례: 외부 연동 규격-SBS 의 stream_id 설명 칸, 마지막 문장만 red_background)."""

    @staticmethod
    def _rt(text, color="default"):
        return {"plain_text": text, "annotations": {"color": color}}

    def test_partial_background_does_not_color_whole_cell(self):
        cell = [self._rt("잘라진 영상의 고유값\n"), self._rt("우리가 만들 것인가?", "red_background")]
        assert n._get_cell_bg(cell) is None

    def test_partial_background_wraps_only_colored_text(self):
        cell = [self._rt("고유값 "), self._rt("우리가 만들 것인가?", "red_background")]
        assert n._rich_text_to_html(cell) == (
            '고유값 <span data-notion-bg="red_background">우리가 만들 것인가?</span>'
        )

    def test_fully_colored_cell_keeps_cell_background(self):
        cell = [self._rt("A", "red_background"), self._rt("B", "red_background")]
        assert n._get_cell_bg(cell) == "red_background"

    def test_whitespace_only_segment_does_not_break_full_cell(self):
        cell = [self._rt("A", "red_background"), self._rt("\n"), self._rt("B", "red_background")]
        assert n._get_cell_bg(cell) == "red_background"


class TestSortPagesForSync:
    """Notion 화면에서 끌어 정한 순서는 API 로 읽을 수 없고, created_time 은 분 단위라
    한꺼번에 옮긴 페이지는 순서가 임의가 된다. 「순서」(Number) 값이 있으면 그 순서를 쓴다."""

    @staticmethod
    def _page(pid, created, order=None):
        props = {"제목": {"type": "title", "title": [{"plain_text": pid}]}}
        if order is not None or pid.startswith("o"):
            props["순서"] = {"type": "number", "number": order}
        return {"id": pid, "created_time": created, "properties": props}

    def test_order_property_wins_over_same_created_time(self):
        t = "2026-11-06T04:00:00.000Z"
        pages = [self._page("b", t, 2), self._page("c", t, 3), self._page("a", t, 1)]
        assert [p["id"] for p in n.sort_pages_for_sync(pages)] == ["a", "b", "c"]

    def test_pages_without_order_follow_by_created_time(self):
        pages = [
            self._page("late", "2026-11-07T00:00:00.000Z"),
            self._page("o-empty", "2026-11-05T00:00:00.000Z"),   # 열은 있지만 값이 빈 칸
            self._page("second", "2026-11-08T00:00:00.000Z", 2),
            self._page("first", "2026-11-09T00:00:00.000Z", 1),
        ]
        assert [p["id"] for p in n.sort_pages_for_sync(pages)] == ["first", "second", "o-empty", "late"]

    def test_no_order_property_keeps_created_time_order(self):
        pages = [self._page("y", "2026-02-01T00:00:00.000Z"), self._page("x", "2026-01-01T00:00:00.000Z")]
        assert [p["id"] for p in n.sort_pages_for_sync(pages)] == ["x", "y"]


# ── 첨부 파일(file·pdf) 블록 ────────────────────────────────────────────────

class TestFileAttachmentBlock:
    """Notion 첨부 파일 블록은 서명 URL 이 1시간 뒤 만료되므로 static/files 로 내려받고,
    Notion 처럼 '확장자 · 파일명 · 크기' 한 줄 카드로 새 탭에 연다."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self._orig = n.STATIC_FILE_DIR
        n.STATIC_FILE_DIR = os.path.join(self.tmpdir, "files", "achievement")

    def teardown_method(self):
        n.STATIC_FILE_DIR = self._orig
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    @staticmethod
    def _resp(content):
        m = MagicMock()
        m.content = content
        m.raise_for_status = lambda: None
        return m

    @staticmethod
    def _block(name, url="https://prod-files-secure.s3.amazonaws.com/x/abc.pdf?X-Amz-Signature=1", b_type="file", kind="file"):
        return {"type": b_type, "id": "f-1", "has_children": False,
                b_type: {"type": kind, kind: {"url": url}, "name": name, "caption": []}}

    def test_safe_name_keeps_korean_and_drops_spaces_parens(self):
        assert n.safe_attachment_name("2026 추계학술대회 프로그램_1022 (3).pdf") == "2026-추계학술대회-프로그램_1022-3.pdf"
        assert n.safe_attachment_name("논문 SBS.PDF") == "논문-SBS.PDF"
        assert n.safe_attachment_name("(  ).pdf") == "file.pdf"

    def test_format_size(self):
        assert n.format_file_size(512) == "512 B"
        assert n.format_file_size(2048) == "2.0 KB"
        assert n.format_file_size(1_258_291) == "1.2 MB"

    @patch.object(n, "requests")
    def test_file_block_downloads_and_renders_card(self, mock_requests):
        mock_requests.get.return_value = self._resp(b"%PDF-" + b"x" * 2043)
        md = n.block_to_markdown(self._block("2026 추계학술대회 프로그램_1022 (3).pdf"), "논문-발표", [0])
        saved = os.path.join(n.STATIC_FILE_DIR, "논문-발표", "2026-추계학술대회-프로그램_1022-3.pdf")
        assert os.path.exists(saved)
        from urllib.parse import quote
        assert f'href="{quote("/files/achievement/논문-발표/2026-추계학술대회-프로그램_1022-3.pdf")}"' in md
        assert all(ord(c) < 128 for c in md.split('<a ')[1].split('>')[0])   # 태그 안은 ASCII 만
        assert 'target="_blank"' in md
        assert ">PDF<" in md
        assert ">2026 추계학술대회 프로그램_1022 (3).pdf<" in md   # 화면에는 원래 이름
        assert ">2.0 KB<" in md
        assert md.startswith("<div") and md.endswith("\n\n")

    @patch.object(n, "requests")
    def test_pdf_block_rendered_same_way(self, mock_requests):
        mock_requests.get.return_value = self._resp(b"%PDF-1")
        md = n.block_to_markdown(self._block("a.pdf", b_type="pdf"), "p", [0])
        assert 'href="/files/achievement/p/a.pdf"' in md

    def test_external_file_links_directly_without_download(self):
        md = n.block_to_markdown(self._block("spec.pdf", url="https://example.com/spec.pdf", kind="external"), "p", [0])
        assert 'href="https://example.com/spec.pdf"' in md
        assert not os.path.exists(os.path.join(n.STATIC_FILE_DIR, "p"))

    def test_name_falls_back_to_url_basename_and_is_html_escaped(self):
        md = n.block_to_markdown(self._block("", url="https://example.com/a%20%3Cb%3E.pdf", kind="external"), "p", [0])
        assert ">a &lt;b&gt;.pdf<" in md

    @patch.object(n, "requests")
    def test_download_failure_keeps_name_without_expiring_link(self, mock_requests):
        mock_requests.get.side_effect = RuntimeError("boom")
        md = n.block_to_markdown(self._block("x.pdf"), "p", [0])
        assert "x.pdf" in md and "X-Amz-Signature" not in md

    @patch.object(n, "requests")
    def test_card_survives_blocks_to_markdown_postprocessing(self, mock_requests):
        mock_requests.get.return_value = self._resp(b"%PDF-1")
        body = n.blocks_to_markdown([self._block("논문 <최종>.pdf")], "p")
        assert '<a class="notion-file__link"' in body
        assert "\\<" not in body.split('class="notion-file__name">')[1].split("</span>")[0]


class TestFileAttachmentCleanup:
    """첨부를 Notion 에서 빼면 사이트에서도 빠져야 한다 — 페이지 재변환 때 안 쓰인 파일 삭제,
    페이지가 사라지면 이미지와 함께 첨부 디렉토리도 삭제."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self._orig = (n.STATIC_FILE_DIR, n.SAVE_DIR, n.STATIC_IMG_DIR)
        self.cwd = os.getcwd(); os.chdir(self.tmpdir)
        n.SAVE_DIR = "docs/achievement"
        n.STATIC_FILE_DIR = "static/files/achievement"
        n.STATIC_IMG_DIR = "static/img/achievement"

    def teardown_method(self):
        n.STATIC_FILE_DIR, n.SAVE_DIR, n.STATIC_IMG_DIR = self._orig
        os.chdir(self.cwd)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    @patch.object(n, "requests")
    def test_rerender_removes_attachment_no_longer_in_page(self, mock_requests):
        m = MagicMock(); m.content = b"%PDF-1"; m.raise_for_status = lambda: None
        mock_requests.get.return_value = m
        stale = "static/files/achievement/p/old.pdf"
        os.makedirs(os.path.dirname(stale)); open(stale, "wb").write(b"old")
        blk = {"type": "file", "id": "f", "has_children": False,
               "file": {"type": "file", "file": {"url": "https://s3/x.pdf?sig=1"}, "name": "new.pdf", "caption": []}}
        n.blocks_to_markdown([blk], "p")
        assert os.path.exists("static/files/achievement/p/new.pdf")
        assert not os.path.exists(stale)

    def test_rerender_without_attachments_removes_dir(self):
        os.makedirs("static/files/achievement/p"); open("static/files/achievement/p/a.pdf", "wb").write(b"x")
        n.blocks_to_markdown([], "p")
        assert not os.path.exists("static/files/achievement/p")

    def test_remove_orphans_deletes_attachment_dir_with_page(self):
        os.makedirs("docs/achievement"); open("docs/achievement/p.md", "w").write("x")
        os.makedirs("static/files/achievement/p"); open("static/files/achievement/p/a.pdf", "wb").write(b"x")
        n.remove_orphans(set(), {"docs/achievement/p.md"})
        assert not os.path.exists("static/files/achievement/p")


# ── 셀·콜아웃 줄바꿈, 굵은 별표 (/docs/guide/4, 2026-12-01) ─────────────────────

def _rt(text, **ann):
    return {"plain_text": text, "annotations": ann, "href": None}


def _table(*rows, row_header=False):
    return {
        "type": "table",
        "table": {"has_column_header": True, "has_row_header": row_header},
        "_children": [{"type": "table_row", "table_row": {"cells": list(r)}} for r in rows],
    }


class TestTableCellLineBreak:

    def test_gfm_cell_newline_becomes_br(self):
        """GFM 셀은 한 줄이어야 하므로 줄바꿈을 <br> 로 옮긴다 — 공백으로 바꾸면 항목이 한 줄로 붙는다."""
        md = n.block_to_markdown(_table(
            [[_rt("옵션")]],
            [[_rt("  • "), _rt("장소", bold=True), _rt(": 김부장의 집\n  • "), _rt("장면 수", bold=True)]],
        ), "p", [0])
        assert md == "| 옵션 |\n| --- |\n| • **장소**: 김부장의 집<br>• **장면 수** |\n\n"

    def test_gfm_cell_code_newline_stays_space(self):
        """코드 스팬 안의 <br> 은 글자로 보이므로 공백을 유지한다."""
        md = n.block_to_markdown(_table([[_rt("h")]], [[_rt("a\nb", code=True)]]), "p", [0])
        assert "| `a b` |" in md

    def test_gfm_cell_outer_newlines_dropped(self):
        md = n.block_to_markdown(_table([[_rt("h")]], [[_rt("\n값\n")]]), "p", [0])
        assert "| 값 |" in md

    def test_html_cell_newline_becomes_br(self):
        md = n.block_to_markdown(_table([[_rt("h")]], [[_rt("가\n\n나")]], row_header=True), "p", [0])
        assert "<th>가<br><br>나</th>" in md


class TestCalloutLineBreak:

    def test_callout_newline_is_hard_break(self):
        md = n.block_to_markdown({
            "type": "callout",
            "callout": {"rich_text": [_rt("첫 줄\n둘째 줄")], "color": "green_background",
                        "icon": {"type": "emoji", "emoji": "🎬"}},
        }, "p", [0])
        assert md == ":::tip\n🎬 첫 줄  \n둘째 줄\n:::\n\n"


class TestAsteriskInsideEmphasis:

    def test_bold_asterisk_alone(self):
        """굵은 '*' 를 그대로 감싸면 '*****' 가 되어 글자로 보인다."""
        assert n.extract_text_from_rich_text([_rt("("), _rt("*", bold=True), _rt(" 표시는 필수)")]) \
            == r"(**\*** 표시는 필수)"

    def test_bold_text_ending_with_asterisk(self):
        assert n.extract_text_from_rich_text([_rt("인물*", bold=True)]) == r"**인물\***"

    def test_plain_asterisk_untouched(self):
        assert n.extract_text_from_rich_text([_rt("a * b")]) == "a * b"


class TestQuoteAndListLineBreak:

    @staticmethod
    def _md(btype, children=None, **extra):
        block = {"type": btype, btype: {"rich_text": [_rt("첫 줄\n둘째 줄")], **extra}}
        if children:
            block["_children"] = children
        return n.block_to_markdown(block, "p", [0], 1)

    def test_quote(self):
        assert self._md("quote") == "> 첫 줄  \n> 둘째 줄\n\n"

    def test_quote_with_children(self):
        child = {"type": "paragraph", "paragraph": {"rich_text": [_rt("자식")]}}
        assert self._md("quote", [child]) == "> 첫 줄  \n> 둘째 줄\n>\n> 자식\n\n"

    def test_bulleted_list_item(self):
        assert self._md("bulleted_list_item") == "- 첫 줄  \n  둘째 줄\n\n"

    def test_numbered_list_item(self):
        assert self._md("numbered_list_item") == "1. 첫 줄  \n   둘째 줄\n\n"

    def test_to_do(self):
        assert self._md("to_do", checked=False) == "- [ ] 첫 줄  \n  둘째 줄\n\n"


# ── 강조 뒤 공백, 빈 콜아웃 아이콘 (/docs/guide/4, 2026-12-01) ─────────────────

class TestInlineSpacing:

    @pytest.mark.parametrize("parts, expected", [
        ([_rt("함께 선택", bold=True), _rt("해서")], "**함께 선택**해서"),
        ([_rt("예: "), _rt("드라마", bold=True), _rt(")")], "예: **드라마**)"),
        ([_rt("01화", code=True), _rt(")")], "`01화`)"),
        ([_rt("가"), _rt("나", bold=True)], "가**나**"),
        ([_rt("가"), _rt("나")], "가나"),
    ])
    def test_no_space_added(self, parts, expected):
        assert n.extract_text_from_rich_text(parts) == expected

    def test_link_followed_by_text(self):
        link = {**_rt("문서"), "href": "https://a.b"}
        assert n.extract_text_from_rich_text([link, _rt("를 참고")]) == "[문서](https://a.b)를 참고"

    @pytest.mark.parametrize("parts, expected", [
        ([_rt("길이(초)", bold=True), _rt("를")], "<strong>길이(초)</strong>를"),
        ([_rt("길이"), _rt("(초)", bold=True), _rt(" 끝")], "길이<strong>(초)</strong> 끝"),
        ([_rt("(초)", italic=True), _rt("를")], "<em>(초)</em>를"),
        ([_rt("(초)", strikethrough=True), _rt("를")], "<del>(초)</del>를"),
    ])
    def test_marker_that_commonmark_cannot_close_uses_html(self, parts, expected):
        """문장부호로 끝난 강조 뒤에 글자가 바로 오면 '**' 가 닫히지 않는다."""
        assert n.extract_text_from_rich_text(parts) == expected

    def test_punctuation_edge_followed_by_punctuation_keeps_marker(self):
        assert n.extract_text_from_rich_text([_rt("(초)", bold=True), _rt(", 끝")]) == "**(초)**, 끝"

    @pytest.mark.parametrize("parts, expected", [
        ([_rt("a", code=True), _rt("b", code=True)], "`a` `b`"),
        ([_rt("가", bold=True), _rt("나", italic=True)], "**가** *나*"),
    ])
    def test_adjacent_markers_keep_space(self, parts, expected):
        assert n.extract_text_from_rich_text(parts) == expected


class TestEmptyCalloutIcon:

    @staticmethod
    def _callout(text):
        return n.block_to_markdown({
            "type": "callout",
            "callout": {"rich_text": [_rt(text)] if text else [], "color": "orange_background",
                        "icon": {"type": "emoji", "emoji": "⚠️"}},
            "_children": [{"type": "bulleted_list_item",
                           "bulleted_list_item": {"rich_text": [_rt("항목")]}}],
        }, "p", [0])

    def test_icon_sits_beside_children(self):
        assert self._callout("") == \
            ':::warning\n<div class="notion-callout-icon">⚠️</div>\n\n- 항목\n:::\n\n'

    def test_callout_with_text_unchanged(self):
        assert self._callout("본문") == ":::warning\n⚠️ 본문\n\n- 항목\n:::\n\n"


class TestEscapeAsciiPlaceholders:
    """<host>·<port> 같은 영문 자리표시는 HTML 태그로 해석돼 화면에서 사라지므로 글자로 남긴다."""

    def test_ascii_placeholder_escaped(self):
        out = n.escape_mdx_angle_brackets("| PUT | http://<host>:<port>/api/v1/video | 수정 |")
        assert out == "| PUT | http://&lt;host&gt;:&lt;port&gt;/api/v1/video | 수정 |"

    def test_uppercase_placeholder_escaped(self):
        assert n.escape_mdx_angle_brackets("<HOST_IP>:<PORT>") == "&lt;HOST_IP&gt;:&lt;PORT&gt;"

    def test_standard_html_tags_kept(self):
        text = "<details>\n<summary><strong>a</strong></summary>\n<table><tbody><tr><td>x<br>y</td></tr></tbody></table>\n</details>"
        assert n.escape_mdx_angle_brackets(text) == text

    def test_inline_code_untouched(self):
        assert n.escape_mdx_angle_brackets("`http://<host>:<port>`") == "`http://<host>:<port>`"


class TestTildeInsideHtmlTable:
    """HTML 표 안은 마크다운으로 해석되지 않아 '\\~' 의 백슬래시가 화면에 그대로 보인다."""

    def test_tilde_in_html_table_not_escaped(self):
        text = "<table><tbody><tr><td>1회~9회</td></tr></tbody></table>"
        assert n.escape_single_tildes(text) == text

    def test_tilde_outside_table_still_escaped(self):
        text = "1회~9회\n\n<table><tbody><tr><td>a~b</td></tr></tbody></table>\n\nc~d"
        assert n.escape_single_tildes(text) == "1회\\~9회\n\n<table><tbody><tr><td>a~b</td></tr></tbody></table>\n\nc\\~d"
