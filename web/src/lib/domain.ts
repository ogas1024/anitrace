import type { components } from '@/api/generated/schema'

export type Work = components['schemas']['Work']
export type WorkDetail = components['schemas']['WorkDetail']
export type WorkListPage = components['schemas']['WorkListPage']
export type Episode = components['schemas']['Episode']
export type BangumiSearchItem = components['schemas']['BangumiSearchItem']
export type BangumiSearchResult = components['schemas']['BangumiSearchResult']
export type BangumiConfigStatus = components['schemas']['BangumiConfigStatus']
export type Footprint = components['schemas']['Footprint']
export type FootprintGroup = components['schemas']['FootprintGroup']
export type FootprintTimeline = components['schemas']['FootprintTimeline']
export type FootprintYearSummary = components['schemas']['FootprintYearSummary']
export type ResourceNote = components['schemas']['ResourceNote']
export type ResourceTags = components['schemas']['ResourceTags']
export type ResourceInspection = components['schemas']['ResourceInspection']
export type MediaBinding = components['schemas']['MediaBinding']
export type EmbyConfigStatus = components['schemas']['EmbyConfigStatus']
export type EmbyLibraryInfo = components['schemas']['EmbyLibraryInfo']
export type EmbyUserInfo = components['schemas']['EmbyUserInfo']
export type EmbyCatalogItem = components['schemas']['EmbyCatalogItem']
export type EmbySeasonPreview = components['schemas']['EmbySeasonPreview']
export type EmbyEpisodePreview = components['schemas']['EmbyEpisodePreview']
export type TMDBConfigStatus = components['schemas']['TMDBConfigStatus']
export type AppSettings = components['schemas']['AppSettings']
export type APITokenInfo = components['schemas']['APITokenInfo']
export type IssuedAPIToken = components['schemas']['IssuedAPIToken']
export type JobInfo = components['schemas']['JobInfo']
export type AuthStatus = components['schemas']['AuthStatusOutputBody']
export type BackupDocument = components['schemas']['BackupDocument']
export type BackupRestoreSummary = components['schemas']['BackupRestoreSummary']

export type CollectionStatus = 'wish' | 'watching' | 'completed' | 'on_hold' | 'dropped'
export type MediaStatus = 'in_library' | 'missing' | 'ambiguous' | 'unknown'
export type EpisodeStatus = 'uncollected' | 'wish' | 'completed' | 'dropped'

export const COLLECTION_STATUS_LABELS: Record<CollectionStatus, string> = {
  watching: '在看',
  wish: '想看',
  completed: '看过',
  on_hold: '搁置',
  dropped: '抛弃',
}

export const COLLECTION_STATUS_ORDER: CollectionStatus[] = [
  'watching',
  'wish',
  'completed',
  'on_hold',
  'dropped',
]

export const PRIMARY_STATUSES: CollectionStatus[] = ['watching', 'wish', 'completed']
export const SECONDARY_STATUSES: CollectionStatus[] = ['on_hold', 'dropped']

export const MEDIA_STATUS_LABELS: Record<MediaStatus, string> = {
  in_library: '已入库',
  missing: '未入库',
  ambiguous: '待确认',
  unknown: '未知',
}

export const MEDIA_FILTER_OPTIONS: Array<{ value: '' | MediaStatus; label: string }> = [
  { value: '', label: '全部' },
  { value: 'missing', label: '未入库' },
  { value: 'in_library', label: '已入库' },
  { value: 'ambiguous', label: '待确认' },
]

export const RESOURCE_RESOLUTIONS = [
  '480p',
  '576p',
  '720p',
  '1080i',
  '1080p',
  '1440p',
  '2160p',
  '4320p',
] as const

export const RESOURCE_SOURCES = [
  'WebRip',
  'WEB-DL',
  'BDRip',
  'Blu-ray',
  'DVD',
  'HDTV',
] as const

export const RESOURCE_VIDEO_CODECS = ['AVC', 'HEVC', 'AV1', 'VP9'] as const
export const RESOURCE_BIT_DEPTHS = [8, 10, 12] as const
export const RESOURCE_AUDIO_CODECS = [
  'AAC',
  'FLAC',
  'Opus',
  'AC3',
  'EAC3',
  'DTS',
  'TrueHD',
  'MP3',
  'PCM',
] as const

export const RESOURCE_SUBTITLE_LANGUAGES: Array<{ value: string; label: string }> = [
  { value: 'zh-Hans', label: '简中' },
  { value: 'zh-Hant', label: '繁中' },
  { value: 'ja', label: '日语' },
  { value: 'en', label: '英语' },
  { value: 'ko', label: '韩语' },
]

export const RESOURCE_SUBTITLE_TYPES: Array<{ value: string; label: string }> = [
  { value: 'softsub', label: '内封软字' },
  { value: 'hardsub', label: '内嵌硬字' },
  { value: 'external', label: '外挂字幕' },
]

export const SUBTITLE_LANGUAGE_LABEL_MAP: Record<string, string> = Object.fromEntries(
  RESOURCE_SUBTITLE_LANGUAGES.map((x) => [x.value, x.label]),
)

export const SUBTITLE_TYPE_LABEL_MAP: Record<string, string> = Object.fromEntries(
  RESOURCE_SUBTITLE_TYPES.map((x) => [x.value, x.label]),
)

export function displayTitle(item: { name_cn?: string; name?: string }): string {
  const cn = (item.name_cn ?? '').trim()
  if (cn) return cn
  return (item.name ?? '').trim() || '未命名作品'
}

export function extractYear(airDate?: string): string {
  const trimmed = (airDate ?? '').trim()
  const match = trimmed.match(/^(\d{4})/)
  return match ? match[1] : ''
}

export function formatEpisodeSort(sort: number): string {
  return Number.isInteger(sort) ? String(sort) : String(sort)
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return '从未'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function todayDateString(): string {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function buildBangumiURL(subjectID: number): string {
  return `https://bgm.tv/subject/${subjectID}`
}

export function buildTMDBURL(target?: string | null): string | null {
  if (!target) return null
  const trimmed = target.trim()
  if (!trimmed) return null
  if (/^https?:\/\//i.test(trimmed)) return trimmed
  const m = trimmed.match(/^(movie|tv)[:/](\d+)(?:[:/]season[:/](\d+))?$/i)
  if (m) {
    const kind = m[1].toLowerCase()
    const id = m[2]
    const season = m[3]
    if (kind === 'tv' && season) {
      return `https://www.themoviedb.org/tv/${id}/season/${season}`
    }
    return `https://www.themoviedb.org/${kind}/${id}`
  }
  return null
}

export function buildResourceSearchLinks(query: string): Array<{ name: string; url: string }> {
  const q = encodeURIComponent(query.trim())
  return [
    { name: '动漫花园', url: `https://share.dmhy.org/topics/list?keyword=${q}` },
    { name: '蜜柑计划', url: `https://mikanani.me/Home/Search?searchstr=${q}` },
    { name: 'Nyaa', url: `https://nyaa.si/?f=0&c=1_0&q=${q}` },
  ]
}

export function isValidCollectionStatus(val?: string | null): val is CollectionStatus {
  return Boolean(val && val in COLLECTION_STATUS_LABELS)
}

export function emptyResourceTags(): ResourceTags {
  return {
    release_groups: [],
    resolution: null,
    source: null,
    video_codec: null,
    video_bit_depth: null,
    audio_codecs: [],
    subtitle_languages: [],
    subtitle_types: [],
  }
}
