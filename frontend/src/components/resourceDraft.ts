import type { Resource, ResourceInput, ResourceTags } from '../api/types'

export function emptyTags(): ResourceTags {
  return {release_groups: [], resolution: null, source: null, video_codec: null,
    video_bit_depth: null, audio_codecs: [], subtitle_languages: [], subtitle_types: []}
}

export function resourceInput(resource: ResourceInput | Resource): ResourceInput {
  return {source_url: resource.source_url, note: resource.note,
    source_title: resource.source_title, tags: resource.tags}
}

export function changeSource(value: ResourceInput, sourceUrl: string): ResourceInput {
  // Titles and labels belong to this version, never silently carry them to a new URL.
  return {...value, source_url: sourceUrl || null, source_title: null, tags: emptyTags()}
}

export function normalizedInput(value: ResourceInput): ResourceInput {
  return {...value, tags: {...value.tags,
    release_groups: [...new Set(value.tags.release_groups.map(group => group.trim()).filter(Boolean))]}}
}

export function canInspectUrl(value: string): boolean {
  try {
    const url = new URL(value)
    // Site support belongs to the backend. This only controls a local API request;
    // an unknown host is never fetched by the backend dispatcher.
    return ['http:', 'https:'].includes(url.protocol) && !!url.hostname &&
      !url.username && !url.password && !/[\s\\]/.test(value)
  } catch { return false }
}
