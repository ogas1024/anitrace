from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Resolution = Literal["480p", "576p", "720p", "1080i", "1080p", "1440p", "2160p", "4320p"]
Source = Literal["WebRip", "WEB-DL", "BDRip", "Blu-ray", "DVD", "HDTV"]
VideoCodec = Literal["AVC", "HEVC", "AV1", "VP9"]
AudioCodec = Literal["AAC", "FLAC", "Opus", "AC3", "EAC3", "DTS", "TrueHD", "MP3", "PCM"]
SubtitleLanguage = Literal["zh-Hans", "zh-Hant", "ja", "en", "ko"]
SubtitleType = Literal["softsub", "hardsub", "external"]


class ResourceTags(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    release_groups: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=8)
    resolution: Resolution | None = None
    source: Source | None = None
    video_codec: VideoCodec | None = None
    video_bit_depth: Literal[8, 10, 12] | None = None
    audio_codecs: list[AudioCodec] = Field(default_factory=list, max_length=9)
    subtitle_languages: list[SubtitleLanguage] = Field(default_factory=list, max_length=5)
    subtitle_types: list[SubtitleType] = Field(default_factory=list, max_length=3)

    @field_validator("release_groups", "audio_codecs", "subtitle_languages", "subtitle_types")
    @classmethod
    def unique_nonblank(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values) or len(set(values)) != len(values):
            raise ValueError("Values must be nonblank and unique")
        return values


class ResourceInspection(BaseModel):
    source_title: str
    tags: ResourceTags
    warnings: list[str]
