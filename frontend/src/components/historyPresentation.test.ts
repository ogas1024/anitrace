import { describe, expect, it } from 'vitest'
import type { TimelineItem } from '../api/historyTypes'
import { episodeLabel, runLabel, timelineGroups, timeLabel } from './historyPresentation'
import { historyMessage } from './useHistoryMutation'

const item = (id: string, run: string | null, time: TimelineItem['watch_time']): TimelineItem => ({id, work_id: 'work', item_type: 'record', run_id: run, episode_id: null, kind: 'work_completed', watch_time: time, source: {kind: 'manual', import_id: null}, revision: 1, recorded_at: '2026-10-27T00:00:00Z', retracted: false, episode: null, work: {id: 'work', bangumi_subject_id: 1, name: 'work', name_cn: '作品', image_url: null}})
describe('remembered dates and groups', () => {
  it('labels only the application viewing number, without lifetime estimates', () => {
    expect(runLabel(1)).toBe('一刷')
    expect(runLabel(2)).toBe('二刷')
    expect(runLabel(3)).toBe('三刷')
    expect(runLabel(25)).toBe('25 刷')
  })
  it('preserves year, month, range, and unknown precision in labels', () => {
    expect(timeLabel({precision: 'year', value: '2018', timezone: 'UTC'})).toBe('2018 年')
    expect(timeLabel({precision: 'month', value: '2018-07', timezone: 'UTC'})).toBe('2018 年 7 月')
    expect(timeLabel({precision: 'unknown'})).toBe('时间未知')
    expect(timeLabel({precision: 'range', from_date: '2018-06-01', to_date: '2018-08-31', timezone: 'UTC'})).toContain('大致范围')
  })
  it('merges same-day entries across pages and deduplicates IDs without mixing runs', () => {
    const exact = item('a', 'run1', {precision: 'exact', value: '2018-06-30T16:30:00Z', timezone: 'UTC'})
    const day = item('b', 'run1', {precision: 'day', value: '2018-07-01', timezone: 'Asia/Singapore'})
    const rewatch = {...day, id: 'c', run_id: 'run2'}
    const groups = timelineGroups([exact, day, rewatch, exact], 'Asia/Singapore')
    expect(groups).toHaveLength(2)
    expect(groups[0].label).toBe('2018-07-01')
    expect(groups[0].items.map(i => i.id)).toEqual(['a', 'b'])
    expect(groups[1].items.map(i => i.id)).toEqual(['c'])
  })
  it('never groups coarse dates under a fabricated natural day', () => {
    const coarse = item('a', null, {precision: 'year', value: '2018', timezone: 'UTC'})
    const day = item('b', null, {precision: 'day', value: '2018-01-01', timezone: 'UTC'})
    const groups = timelineGroups([coarse, day], 'UTC')
    expect(groups).toHaveLength(2)
    expect(groups[0].label).toBe('2018 年')
  })
  it('keeps two independently recorded whole-work viewings separate on the same day', () => {
    const first = item('first', null, {precision: 'day', value: '2018-07-01', timezone: 'UTC'})
    const second = {...first, id: 'second'}
    expect(timelineGroups([first, second, first], 'UTC').map(group => group.items.map(row => row.id))).toEqual([['first'], ['second']])
  })
  it('shows actual SP and decimal chapter identity and names', () => {
    expect(episodeLabel({episode_id: 1, episode_type: 0, sort: 8.5, name: '', name_cn: '间章'})).toBe('第8.5 集 · 间章')
    expect(episodeLabel({episode_id: 2, episode_type: 1, sort: 1, name: 'Special', name_cn: ''})).toBe('SP 1 · Special')
  })
  it('reports saved local facts separately from failed or uncertain remote status', () => {
    const op = {id: 'op', kind: 'watch_action', state: 'failed' as const, local_result: 'saved' as const, episode_results: [], error: {code: 'REJECTED', message: '拒绝写入'}, work: null}
    expect(historyMessage(op)).toContain('本地观看记录已保存。Bangumi 未同步')
    expect(historyMessage({...op, state: 'uncertain'})).toContain('结果待确认；不会重复发送')
    expect(historyMessage({...op, local_result: 'pending'})).toContain('本地观看动作尚待确认')
  })
})

it('compresses only genuinely consecutive integer chapters and keeps skips, SP and fractions', async () => {
  const {episodeRange, eventSummary} = await import('./historyPresentation')
  const ep = (id: number, sort: number, type = 0) => ({episode_id: id, sort, episode_type: type, name: '', name_cn: ''})
  expect(episodeRange([ep(1, 1), ep(2, 2), ep(3, 4), ep(4, 8.5), ep(5, 1, 1)]))
    .toBe('第 1–2、4 集、第8.5 集、SP 1')
  const base = item('a', 'run1', {precision: 'day', value: '2018-07-01', timezone: 'UTC'})
  if (base.item_type !== 'record') throw new Error('Expected record fixture')
  const records: TimelineItem[] = [1, 2, 4].map(id => ({...base, id: String(id), item_type: 'record', kind: 'episode_completed', episode_id: id, episode: ep(id, id)}))
  expect(eventSummary(records)).toBe('观看第 1–2、4 集')
  expect(eventSummary([...records, {...records[0], id: 'repeat'}])).toContain('含 1 次单集重看')
})
