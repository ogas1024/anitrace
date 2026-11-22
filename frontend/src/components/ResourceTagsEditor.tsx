import { DisclosureSummary } from './ui/DisclosureSummary'
import { Select } from './ui/Select'
import { Input } from './ui/Input'
import { Checkbox } from './ui/Checkbox'
import type { ResourceTags } from '../api/types'

const languages = {'zh-Hans': '简体', 'zh-Hant': '繁体', ja: '日语', en: '英语', ko: '韩语'} as const
const subtitleTypes = {softsub: '内封', hardsub: '内嵌（硬字幕）', external: '外挂'} as const

export function TagChips({tags}: {tags: ResourceTags}) {
  const labels = [...tags.release_groups, tags.resolution, tags.source, tags.video_codec,
    tags.video_bit_depth ? `${tags.video_bit_depth}-bit` : null, ...tags.audio_codecs,
    ...tags.subtitle_languages.map(value => languages[value]),
    ...tags.subtitle_types.map(value => subtitleTypes[value])].filter(Boolean)
  return labels.length > 0 ? <ul className="resource-tags" aria-label="资源标签">
    {labels.map((value, index) => <li key={`${index}-${value}`}>{value}</li>)}
  </ul> : null
}

export function ResourceTagsEditor({tags, onChange, disabled}: {
  tags: ResourceTags
  onChange: (value: ResourceTags) => void
  disabled: boolean
}) {
  function select<K extends keyof ResourceTags>(key: K, value: ResourceTags[K]) {
    onChange({...tags, [key]: value})
  }
  return <details className="tag-adjustments">
    <DisclosureSummary>调整标签 <span className="optional">可留空</span></DisclosureSummary>
    <fieldset disabled={disabled}>
      <label htmlFor="release-groups">发布组 <span className="optional">多个用逗号分隔</span></label>
      <Input id="release-groups" value={tags.release_groups.join(',')} maxLength={808}
        onChange={event => select('release_groups', event.target.value.split(/[,，、]/))} />
      <div className="tag-select-grid">
        {([
          ['resolution', '分辨率', ['480p', '576p', '720p', '1080i', '1080p', '1440p', '2160p', '4320p']],
          ['source', '片源', ['WebRip', 'WEB-DL', 'BDRip', 'Blu-ray', 'DVD', 'HDTV']],
          ['video_codec', '视频编码', ['AVC', 'HEVC', 'AV1', 'VP9']],
        ] as const).map(([key, label, values]) => <div key={key}>
          <label htmlFor={`tag-${key}`}>{label}</label>
          <Select id={`tag-${key}`} disabled={disabled} value={tags[key] ?? ''}
            onValueChange={value => select(key, (value || null) as typeof tags[typeof key])}
            options={[{value: '', label: '未标注'}, ...values.map(value => ({value, label: value}))]} />
        </div>)}
        <div><label htmlFor="tag-bit-depth">视频位深</label>
          <Select id="tag-bit-depth" disabled={disabled} value={String(tags.video_bit_depth ?? '')}
            onValueChange={value => select('video_bit_depth', value ? Number(value) as 8 | 10 | 12 : null)}
            options={[{value: '', label: '未标注'}, ...[8, 10, 12].map(value => ({value: String(value), label: `${value}-bit`}))]} />
        </div>
      </div>
      {([
        ['audio_codecs', '音频编码', {AAC:'AAC', FLAC:'FLAC', Opus:'Opus', AC3:'AC3', EAC3:'EAC3', DTS:'DTS', TrueHD:'TrueHD', MP3:'MP3', PCM:'PCM'}],
        ['subtitle_languages', '字幕语言', languages],
        ['subtitle_types', '字幕封装', subtitleTypes],
      ] as const).map(([key, label, values]) => <fieldset className="tag-options" key={key}>
        <legend>{label}</legend>
        {Object.entries(values).map(([value, text]) => <label key={value}>
          <Checkbox disabled={disabled} checked={(tags[key] as string[]).includes(value)}
            onCheckedChange={checked => select(key, (checked ? [...tags[key], value] : tags[key].filter(item => item !== value)) as typeof tags[typeof key])} />
          {text}
        </label>)}
      </fieldset>)}
    </fieldset>
  </details>
}
