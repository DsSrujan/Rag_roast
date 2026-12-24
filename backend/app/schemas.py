"""Pydantic request and response schemas for RepoRoast."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class IngestRepoRequest(BaseModel):
    """Payload for ingesting a public GitHub repository."""

    url: str = Field(..., min_length=1, description="Public GitHub repository URL")


class RepoSummary(BaseModel):
    """Summary metadata for an ingested repository."""

    id: int
    owner: str
    name: str
    url: str
    default_branch: str
    total_files: int
    total_chunks: int
    total_commits: int
    status: str
    created_at: str
    updated_at: str


class RepoDetail(RepoSummary):
    """Detailed repository view including stored overview artifacts."""

    file_tree: str
    readme_content: str
    config_summary: str


class HeatmapCell(BaseModel):
    """Commit count for a single (weekday, hour) bucket."""

    weekday: int
    weekday_label: str
    hour: int
    count: int


class ContributorStat(BaseModel):
    """Aggregated commit habit metrics for a single contributor."""

    author_name: str
    commits: int
    insertions: int
    deletions: int
    late_night_commits: int
    weekend_commits: int
    avg_diff_size: float
    late_night_pct: float


class CursedCommit(BaseModel):
    """Commit ranked high on the cursed commit leaderboard."""

    sha: str
    short_sha: str
    author_name: str
    authored_at: str
    weekday: int
    hour: int
    message: str
    files_changed: int
    insertions: int
    deletions: int
    curse_score: int
    reasons: list[str]


class FileHotspot(BaseModel):
    """Frequently modified file with cumulative line churn."""

    file_path: str
    touch_count: int
    insertions: int
    deletions: int
    total_churn: int


class RepoStatsSummary(BaseModel):
    """Top-level commit analytics summary."""

    total_commits: int
    unique_contributors: int
    total_insertions: int
    total_deletions: int
    late_night_commits: int
    weekend_commits: int
    avg_diff_size: float


class RepoStatsResponse(BaseModel):
    """Instant-layer analytics response for the /roast dashboard."""

    repo_id: int
    owner: str
    name: str
    url: str
    default_branch: str
    anonymised: bool
    summary: RepoStatsSummary
    heatmap: list[HeatmapCell]
    contributors: list[ContributorStat]
    cursed_commits: list[CursedCommit]
    file_hotspots: list[FileHotspot]


class ChatMessage(BaseModel):
    """A single turn in chat history."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class ChatRequest(BaseModel):
    """Request body for POST /api/chat SSE endpoint."""

    repo_id: int
    message: str = Field(..., min_length=1, max_length=4000)
    history: list[ChatMessage] = Field(default_factory=list)
    api_key: str | None = Field(default=None, max_length=300)


class RoastRequest(BaseModel):
    """Request body for POST /api/roast SSE endpoint."""

    repo_id: int
    intensity: Literal["Mild", "Medium", "Brutal"] = "Medium"
    anonymise: bool = False
    api_key: str | None = Field(default=None, max_length=300)

    @field_validator("intensity", mode="before")
    @classmethod
    def _normalize_intensity(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().capitalize()
        return value


class CreateRoomRequest(BaseModel):
    """Request body to create a shareable Team Collaboration Room."""

    repo_id: int


class RoomSummary(BaseModel):
    """Summary metadata for a collaboration room."""

    id: str
    repo_id: int
    created_at: str


class RoomMessage(BaseModel):
    """Persisted message inside a collaboration room."""

    id: int
    room_id: str
    role: Literal["user", "assistant"]
    author_name: str
    content: str
    citations: list[dict] = Field(default_factory=list)
    created_at: str


class RoomDetail(RoomSummary):
    """Full collaboration room details with repository metadata and chat history."""

    repo_owner: str
    repo_name: str
    repo_url: str
    default_branch: str
    messages: list[RoomMessage] = Field(default_factory=list)
