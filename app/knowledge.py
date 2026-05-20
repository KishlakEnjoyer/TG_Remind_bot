from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.db import Database

logger = logging.getLogger(__name__)

MAX_CARD_CHARS = 1800
MIN_CARD_CHARS = 80

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
IMAGE_RE = re.compile(r"!\[\[[^\]]+\]\]")
WIKI_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MULTI_SPACE_RE = re.compile(r"[ \t]+")


@dataclass(frozen=True)
class CardDraft:
    topic: str
    subtopic: str
    question_ru: str
    answer_ru: str
    explanation_ru: str
    question_en: str
    answer_en: str
    explanation_en: str
    source_file: str
    source_anchor: str
    source_text: str
    source_key: str
    source_hash: str


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _clean_markdown(text: str) -> str:
    text = IMAGE_RE.sub("", text)
    text = WIKI_LINK_RE.sub(lambda match: match.group(2) or match.group(1), text)
    text = MARKDOWN_LINK_RE.sub(r"\1", text)
    lines = []
    for line in text.splitlines():
        stripped = line.rstrip()
        if stripped.startswith("---"):
            continue
        lines.append(MULTI_SPACE_RE.sub(" ", stripped))
    return "\n".join(lines).strip()


def _safe_title(value: str, fallback: str) -> str:
    value = _clean_markdown(value).replace("#", "").strip()
    return value[:255] or fallback


def _topic_for_file(base_path: Path, file_path: Path) -> str:
    relative = file_path.relative_to(base_path)
    if len(relative.parts) > 1:
        return relative.parts[0]
    return file_path.stem


def _chunks(text: str, max_chars: int = MAX_CARD_CHARS) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]

    paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()]
    result: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                result.append(current.strip())
                current = ""
            for start in range(0, len(paragraph), max_chars):
                result.append(paragraph[start : start + max_chars].strip())
            continue

        candidate = f"{current}\n\n{paragraph}".strip()
        if len(candidate) > max_chars and current:
            result.append(current.strip())
            current = paragraph
        else:
            current = candidate

    if current:
        result.append(current.strip())
    return result


def _raw_sections(file_path: Path, text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_heading = file_path.stem
    current_lines: list[str] = []

    def flush() -> None:
        body = _clean_markdown("\n".join(current_lines))
        if len(body) >= MIN_CARD_CHARS:
            sections.append((current_heading, body))

    for line in text.splitlines():
        heading_match = HEADING_RE.match(line)
        if heading_match:
            flush()
            current_heading = heading_match.group(2)
            current_lines = []
            continue
        current_lines.append(line)

    flush()
    if not sections:
        body = _clean_markdown(text)
        if len(body) >= MIN_CARD_CHARS:
            sections.append((file_path.stem, body))
    return sections


def _iter_markdown_files(base_path: Path, excluded_dirs: set[str]) -> list[Path]:
    files: list[Path] = []
    for path in base_path.rglob("*.md"):
        if any(part in excluded_dirs for part in path.relative_to(base_path).parts[:-1]):
            continue
        files.append(path)
    return sorted(files)


def build_card_drafts(settings: Settings) -> list[CardDraft]:
    base_path = settings.knowledge_base_path
    if not base_path.exists():
        logger.warning("Knowledge base path does not exist: %s", base_path)
        return []
    if not base_path.is_dir():
        logger.warning("Knowledge base path is not a directory: %s", base_path)
        return []

    excluded_dirs = {".git", ".obsidian", *settings.knowledge_exclude_dirs}
    drafts: list[CardDraft] = []

    for file_path in _iter_markdown_files(base_path, excluded_dirs):
        try:
            text = file_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = file_path.read_text(encoding="utf-8", errors="ignore")

        relative_file = file_path.relative_to(base_path).as_posix()
        topic = _safe_title(_topic_for_file(base_path, file_path), file_path.stem)

        for section_index, (heading, body) in enumerate(_raw_sections(file_path, text), start=1):
            body_chunks = _chunks(body)
            for chunk_index, chunk in enumerate(body_chunks, start=1):
                subtopic = _safe_title(heading, file_path.stem)
                if len(body_chunks) > 1:
                    subtopic = f"{subtopic} / {chunk_index}"
                source_anchor = f"{heading}#{section_index}.{chunk_index}"
                source_key = _sha256(f"{relative_file}:{section_index}:{chunk_index}")
                source_hash = _sha256(chunk)
                question_ru = f"Что важно помнить про «{subtopic}»?"
                question_en = f"What should you remember about \"{subtopic}\"?"
                explanation_ru = f"Источник: {relative_file}"
                explanation_en = f"Source: {relative_file}"

                drafts.append(
                    CardDraft(
                        topic=topic,
                        subtopic=subtopic,
                        question_ru=question_ru,
                        answer_ru=chunk,
                        explanation_ru=explanation_ru,
                        question_en=question_en,
                        answer_en=chunk,
                        explanation_en=explanation_en,
                        source_file=relative_file,
                        source_anchor=source_anchor,
                        source_text=chunk,
                        source_key=source_key,
                        source_hash=source_hash,
                    )
                )

    return drafts


async def sync_knowledge_base(db: Database, settings: Settings) -> int:
    base_path = settings.knowledge_base_path
    if not base_path.exists() or not base_path.is_dir():
        logger.warning("Knowledge sync skipped, path is unavailable: %s", base_path)
        return 0

    drafts = build_card_drafts(settings)
    await db.execute("UPDATE cards SET is_active = 0")

    if not drafts:
        logger.warning("Knowledge sync found no markdown sections in %s", base_path)
        return 0

    await db.executemany(
        """
        INSERT INTO cards (
            topic, subtopic, question_ru, answer_ru, explanation_ru,
            question_en, answer_en, explanation_en,
            source_file, source_anchor, source_text, source_key, source_hash, is_active
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1) AS inserted
        ON DUPLICATE KEY UPDATE
            topic = inserted.topic,
            subtopic = inserted.subtopic,
            question_ru = inserted.question_ru,
            answer_ru = inserted.answer_ru,
            explanation_ru = inserted.explanation_ru,
            question_en = inserted.question_en,
            answer_en = inserted.answer_en,
            explanation_en = inserted.explanation_en,
            source_file = inserted.source_file,
            source_anchor = inserted.source_anchor,
            source_text = inserted.source_text,
            source_hash = inserted.source_hash,
            is_active = 1,
            updated_at = CURRENT_TIMESTAMP(6)
        """,
        (
            (
                draft.topic,
                draft.subtopic,
                draft.question_ru,
                draft.answer_ru,
                draft.explanation_ru,
                draft.question_en,
                draft.answer_en,
                draft.explanation_en,
                draft.source_file,
                draft.source_anchor,
                draft.source_text,
                draft.source_key,
                draft.source_hash,
            )
            for draft in drafts
        ),
    )
    logger.info("Knowledge sync finished: %s active cards", len(drafts))
    return len(drafts)
