// AniTrace DTOs only. Keep aligned with the backend's generated OpenAPI.
export interface Resource {
  source_url: string | null
  note: string
  source_title: string | null
  tags: ResourceTags
  updated_at: string | null
}

export interface ResourceTags {
  release_groups: string[]
  resolution: '480p' | '576p' | '720p' | '1080i' | '1080p' | '1440p' | '2160p' | '4320p' | null
  source: 'WebRip' | 'WEB-DL' | 'BDRip' | 'Blu-ray' | 'DVD' | 'HDTV' | null
  video_codec: 'AVC' | 'HEVC' | 'AV1' | 'VP9' | null
  video_bit_depth: 8 | 10 | 12 | null
  audio_codecs: ('AAC' | 'FLAC' | 'Opus' | 'AC3' | 'EAC3' | 'DTS' | 'TrueHD' | 'MP3' | 'PCM')[]
  subtitle_languages: ('zh-Hans' | 'zh-Hant' | 'ja' | 'en' | 'ko')[]
  subtitle_types: ('softsub' | 'hardsub' | 'external')[]
}

export interface ResourceInspection {
  source_title: string
  tags: ResourceTags
  warnings: string[]
}

export type ResourceInput = Pick<Resource, 'source_url' | 'note' | 'source_title' | 'tags'>
export type CollectionStatus = 'wish' | 'watching' | 'completed' | 'on_hold' | 'dropped'

export interface WorkDetail {
  id: string
  bangumi_subject_id: number
  title: string
  original_title: string
  summary: string
  image_url: string | null
  air_date: string | null
  score: number | null
  rank: number | null
  collection: { present: boolean; status: CollectionStatus | null; revision: number }
  media: {
    state: 'unlinked' | 'present' | 'absent' | 'unknown'
    last_known_state: 'present' | 'absent' | null
    checked_at: string | null
    stale: boolean
  }
  resource: Resource
  bindings: {
    id: string
    kind: 'movie' | 'season'
    emby_server_id: string
    emby_item_id: string | null
    tmdb_id: string | null
    season_number: number | null
    episode_start: number | null
    episode_end: number | null
    confirmed_at: string
  }[]
  links: {
    bangumi: string | null
    tmdb_source?: 'manual' | 'emby' | 'wikidata' | 'tmdb' | null
    tmdb: {label: string; url: string}[]
    emby: {label: string; url: string}[]
  }
}

export type WorkCard = Pick<WorkDetail, 'id' | 'bangumi_subject_id' | 'title' | 'image_url' | 'air_date' | 'score' | 'rank' | 'collection' | 'media'>
export interface WorkPageResult {items: WorkCard[]; total: number; limit: number; offset: number}

export interface MediaCandidate {
  item_id: string
  kind: 'movie' | 'series' | 'season'
  name: string
  year: number | null
  tmdb_id: string | null
  season_number: number | null
  series_item_id: string | null
  match_reason: string
}
export interface CandidatePage {items: MediaCandidate[]; total: number; limit: number; offset: number}
export interface BindingInput {
  kind: 'movie' | 'season'
  emby_item_id: string
  episode_start: number | null
  episode_end: number | null
}
