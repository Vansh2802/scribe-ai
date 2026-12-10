"""Pydantic request/response models (shared by API and renderer)."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app import config


class RenderOptions(BaseModel):
    """How to lay out handwritten text. All fields have sensible defaults."""
    paper: Literal["ruled", "plain", "grid"] = "ruled"
    page_size: Literal["A4"] = "A4"
    font_size: float = Field(config.DEFAULT_FONT_SIZE, ge=0.15, le=0.8,
                             description="x-height as a fraction of line spacing")
    line_spacing: float = Field(config.DEFAULT_LINE_SPACING_MM, ge=5, le=20, description="mm")
    margin_left: float = Field(config.DEFAULT_MARGIN_LEFT_MM, ge=0, le=80, description="mm")
    margin_right: float = Field(config.DEFAULT_MARGIN_RIGHT_MM, ge=0, le=80, description="mm")
    margin_top: float = Field(config.DEFAULT_MARGIN_TOP_MM, ge=5, le=80, description="mm")
    ink_color: str | None = Field(None, description="Hex like '#1a237e'; null keeps pen colour")
    variation: float = Field(0.6, ge=0.0, le=1.0, description="0 = neat, 1 = messy")
    seed: int | None = None

    @field_validator("ink_color")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = v.lstrip("#")
        if len(s) != 6 or any(c not in "0123456789abcdefABCDEF" for c in s):
            raise ValueError("ink_color must be a hex colour like '#1a237e'")
        return "#" + s.lower()


class GenerateRequest(BaseModel):
    style_id: str
    text: str = Field(..., min_length=1, max_length=config.MAX_TEXT_CHARS)
    options: RenderOptions = RenderOptions()
    format: Literal["png", "pdf"] = "png"


class StyleCreated(BaseModel):
    style_id: str
    name: str
    glyph_count: int
    missing_chars: list[str]
    warnings: list[str]


class StyleSummary(BaseModel):
    style_id: str
    name: str
    created_at: str
    glyph_count: int


class GlyphInfo(BaseModel):
    char: str
    variant: int
    file: str
    width: int
    height: int
    baseline_offset: int


class StyleDetail(StyleSummary):
    avg_x_height: float
    avg_glyph_height: float
    missing_chars: list[str]
    warnings: list[str]
    glyphs: list[GlyphInfo]


class Health(BaseModel):
    status: str = "ok"
