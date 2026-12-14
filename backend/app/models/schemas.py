"""Pydantic request/response models (shared by API and renderer)."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app import config


class RenderOptions(BaseModel):
    """How to lay out handwritten text. All fields have sensible defaults."""
    paper: Literal["ruled", "plain", "grid"] = "ruled"
    page_size: Literal["A4"] = "A4"
    font_size: float | None = Field(None, ge=0.15, le=0.8,
                                    description="x-height as a fraction of line spacing; "
                                                "null = as big as you write on ruled paper (from your notes)")
    line_spacing: float = Field(config.DEFAULT_LINE_SPACING_MM, ge=5, le=20, description="mm")
    margin_left: float = Field(config.DEFAULT_MARGIN_LEFT_MM, ge=0, le=80, description="mm")
    margin_right: float = Field(config.DEFAULT_MARGIN_RIGHT_MM, ge=0, le=80, description="mm")
    margin_top: float = Field(config.DEFAULT_MARGIN_TOP_MM, ge=5, le=80, description="mm")
    ink_color: str | None = Field(None, description="Hex like '#1a237e'; null keeps pen colour")
    variation: float = Field(0.6, ge=0.0, le=1.0, description="0 = neat, 1 = messy")
    seed: int | None = None
    use_habits: bool = Field(True, description="Apply spacing/slant/wobble learned from your pages")
    mistakes: bool = Field(True, description="Occasionally write a crossed-out typo (rate learned from your pages)")
    ai_letters: bool = Field(True, description="Mix in new letter variants from the trained AI model")
    joined: bool = Field(False, description="Link neighbouring lowercase letters with pen strokes (cursive prototype)")
    real_words: bool = Field(True, description="Use whole words from your word sheet where possible")
    look: Literal["clean", "photo"] = Field("clean", description="clean page, or as if photographed with a phone")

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
    format: Literal["png", "pdf", "jpg"] = "png"


class AssignmentText(BaseModel):
    """Text read from an uploaded assignment (Convert page)."""
    filename: str
    text: str
    chars: int
    truncated: bool = Field(False, description=f"True if cut at {config.MAX_TEXT_CHARS} characters")


class PagePreviews(BaseModel):
    """Every handwritten page as a small JPEG data URL."""
    pages: list[str]


class StyleCreated(BaseModel):
    """Returned after uploading template scans and/or writing samples."""
    style_id: str
    name: str
    glyph_count: int
    missing_chars: list[str]
    warnings: list[str]
    habit_report: dict | None = None
    word_count: int = 0


class StyleSummary(BaseModel):
    style_id: str
    name: str
    created_at: str
    glyph_count: int
    word_count: int = 0
    has_habits: bool = False
    model_status: Literal["none", "training", "ready", "failed"] = "none"


class GlyphInfo(BaseModel):
    char: str
    variant: int
    file: str
    width: int
    height: int
    baseline_offset: int


class WordInfo(BaseModel):
    word: str
    variant: int
    file: str
    baseline_offset: int


class StyleDetail(StyleSummary):
    avg_x_height: float
    avg_glyph_height: float
    missing_chars: list[str]
    warnings: list[str]
    glyphs: list[GlyphInfo]
    words: list[WordInfo] = []
    extra_words: list[str] = []
    habits: dict | None = None
    habit_report: dict | None = None
    debug_images: list[str] = []
    model_info: dict | None = None
    model_progress: dict | None = None
    model_error: str | None = None


class ExtraSheetRequest(BaseModel):
    """The assignment text the subject words are picked from."""
    text: str = Field(..., min_length=1, max_length=config.MAX_TEXT_CHARS)


class ExtraSheetInfo(BaseModel):
    words: list[str] = Field(description="words on the page, most used first")
    left_out: int = Field(0, description="subject words that didn't fit on the page")


class TrainStarted(BaseModel):
    style_id: str
    model_status: str
    message: str


class Health(BaseModel):
    status: str = "ok"


class Credentials(BaseModel):
    """Email + password, used to register and to log in."""
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        user, _, domain = v.partition("@")
        if not user or "." not in domain or " " in v:
            raise ValueError("enter a valid email address")
        return v


class Registration(Credentials):
    """Like Credentials, but the password must follow the rules for new accounts."""

    @field_validator("password")
    @classmethod
    def _strong_enough(cls, v: str) -> str:
        if len(v) < config.PASSWORD_MIN_LEN:
            raise ValueError(f"password must be at least {config.PASSWORD_MIN_LEN} characters")
        if len(v.encode("utf-8")) > config.PASSWORD_MAX_BYTES:
            raise ValueError(f"password must be at most {config.PASSWORD_MAX_BYTES} bytes")
        return v


class UserOut(BaseModel):
    id: str
    email: str
    created_at: str


class AuthResult(BaseModel):
    """Returned by register/login. The token is also set as an httpOnly cookie;
    it is returned here too so tools like /docs or curl can send it as a Bearer header."""
    user: UserOut
    access_token: str
    token_type: str = "bearer"
