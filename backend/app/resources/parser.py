"""Small explicit rules. Results describe a title, never verified media files."""
import re
import unicodedata

from app.resources.tags import ResourceInspection, ResourceTags

# Keep aliases here, not in API routes or UI. Unknown words stay in the raw title.
RULES = {
    "resolution": {
        **{value: value for value in ("480p", "576p", "720p", "1080i", "1080p", "1440p", "2160p", "4320p")},
        "2160p": r"2160p|4k", "4320p": r"4320p|8k",
    },
    "source": {
        "WebRip": r"web[- _]?rip", "WEB-DL": r"web[- _]?dl",
        "BDRip": r"bd[- _]?rip", "Blu-ray": r"blu[- ]?ray|bd",
        "DVD": r"dvd(?:rip)?", "HDTV": r"hdtv",
    },
    "video_codec": {"AVC": r"avc|h\.?264|x264", "HEVC": r"hevc|h\.?265|x265", "AV1": "av1", "VP9": "vp9"},
    "video_bit_depth": {8: r"8[- _]?bits?", 10: r"10[- _]?bits?|hi10p", 12: r"12[- _]?bits?"},
    "audio_codecs": {
        "AAC": r"aac(?:[- ]?lc)?", "FLAC": "flac", "Opus": "opus", "AC3": r"ac-?3",
        "EAC3": r"e-?ac-?3|ddp", "DTS": r"dts(?:-hd(?:[- ]ma)?)?", "TrueHD": "truehd",
        "MP3": "mp3", "PCM": r"l?pcm",
    },
}


def matches(pattern: str, text: str) -> bool:
    return bool(re.search(r"(?<![a-z0-9])(?:" + pattern + r")(?![a-z0-9])", text, re.I))


def parse_title(title: str) -> ResourceInspection:
    if not title.strip() or len(title) > 1000:
        raise ValueError("Title must be 1–1000 characters")
    text = unicodedata.normalize("NFKC", title).replace("【", "[").replace("】", "]")
    tags = ResourceTags()
    warnings: list[str] = []
    labels = {"resolution": "分辨率", "source": "片源", "video_codec": "视频编码", "video_bit_depth": "位深"}
    for field, aliases in RULES.items():
        # E-AC3 must not additionally become AC3; BDRip must not become Blu-ray.
        target = re.sub(r"e-?ac-?3", "EAC3", text, flags=re.I) if field == "audio_codecs" else text
        found = [value for value, pattern in aliases.items() if matches(pattern, target)]
        if field == "audio_codecs":
            tags.audio_codecs = found
        elif len(found) == 1:
            setattr(tags, field, found[0])
        elif len(found) > 1:
            warnings.append(f"标题出现多个{labels[field]}，已留空，请确认。")

    # Only explicit language markers. Bare “双语” does not imply Chinese/Japanese.
    simplified = bool(re.search(r"简繁|簡繁|繁简|繁簡|简体|簡體|简中|簡中|简日|簡日|简英|簡英", text)) or matches("chs|sc|gb", text)
    traditional = bool(re.search(r"简繁|簡繁|繁简|繁簡|繁体|繁體|繁中|繁日|繁英", text)) or matches("cht|tc|big5", text)
    if simplified:
        tags.subtitle_languages.append("zh-Hans")
    if traditional:
        tags.subtitle_languages.append("zh-Hant")
    if re.search(r"[简簡繁中]日(?:双语|雙語|字幕)|日[中简簡繁](?:双语|雙語|字幕)|日[文语語]字幕", text) or matches(r"(?:jpn|japanese)[- _]+subs?", text):
        tags.subtitle_languages.append("ja")
    if re.search(r"[简簡繁中]英(?:双语|雙語|字幕)|英[文语語]字幕", text) or matches(r"(?:eng|english)[- _]+subs?", text):
        tags.subtitle_languages.append("en")
    if re.search(r"韩[文语]字幕|韓[文語]字幕", text) or matches(r"(?:kor|korean)[- _]+subs?", text):
        tags.subtitle_languages.append("ko")
    if re.search(r"双语|雙語", text) and len(tags.subtitle_languages) < 2:
        warnings.append("“双语”未指明完整字幕语言，请确认；不会根据作品语言猜测。")

    for value, pattern in {"softsub": r"内封|內封|softsub", "hardsub": r"内嵌|內嵌|硬字幕|hardsub", "external": r"外挂|外掛|外置字幕|external\s+sub"}.items():
        if re.search(pattern, text, re.I):
            tags.subtitle_types.append(value)
    if "hardsub" in tags.subtitle_types:
        warnings.append("标题“内嵌/硬字幕”按压入画面识别，命名可能不严谨，可手动修正。")

    # Leading groups only. Exclude release dates, generic bracket labels and technical fields.
    known_groups = {"lolihouse": "LoliHouse", "vcb-studio": "VCB-Studio", "erai-raws": "Erai-raws", "subsplease": "SubsPlease"}
    prefix = re.match(r"^\s*((?:\[[^\[\]]+\]\s*)+)", text)
    if prefix:
        for block in re.findall(r"\[([^\[\]]+)\]", prefix[1]):
            for candidate in re.split(r"\s*(?:&|×|\+)\s*", block):
                candidate = candidate.strip()
                if candidate.casefold() in known_groups:
                    group = known_groups[candidate.casefold()]
                elif re.search(r"(?:字幕[组組]|[汉漢]化[组組]|[压壓]制[组組])$", candidate):
                    group = candidate
                else:
                    continue
                if group not in tags.release_groups and len(group) <= 100 and len(tags.release_groups) < 8:
                    tags.release_groups.append(group)
    if not tags.release_groups:
        warnings.append("未可靠识别发布组，可手动填写；不会把第一个方括号直接当组名。")
    return ResourceInspection(source_title=title, tags=tags, warnings=warnings)
