import type { WorkDetail } from './types'

export type WatchTime = {precision: 'unknown'} | {precision: 'exact' | 'day' | 'month' | 'year'; value: string; timezone: string} | {precision: 'range'; from_date: string; to_date: string; timezone: string}
export interface Run {id: string; work_id: string; state: 'draft' | 'active' | 'paused' | 'ended'; result: 'completed' | 'abandoned' | 'unknown' | null; start_time: WatchTime; end_time: WatchTime; revision: number}
export interface Baseline {id: string; work_id: string; watch_time: WatchTime; revision: number; source: {kind: 'manual' | 'bangumi_baseline'; import_id: string | null}}
export interface WatchRecord {id: string; work_id: string; run_id: string | null; episode_id: number | null; kind: 'started' | 'paused' | 'resumed' | 'abandoned' | 'episode_completed' | 'work_completed'; watch_time: WatchTime; recorded_at: string; source: {kind: 'manual' | 'emby'; import_id: string | null}; revision: number; retracted: boolean}
export interface EpisodeIdentity {episode_id: number; episode_type: number; sort: number; name: string; name_cn: string}
export interface Episode extends EpisodeIdentity {episode_status: 'uncollected' | 'wish' | 'completed' | 'dropped' | null; provider_updated_at: string | null; run_completed: boolean; completed_records: {id: string; revision: number}[]}
export interface Episodes {items: Episode[]; total: number; offset: number; limit: number; episode_revision: number; checked_at: string; stale: boolean; refresh_error: string | null}
export interface ResumePoint {id: string; run_id: string | null; episode_id: number; position_seconds: number | null; revision: number}
export interface Watching {run_progress: {run_id: string; completed_episode_count: number}[]; baseline: Baseline | null; runs: Run[]; current_run: Run | null; resume_point: ResumePoint | null; hint: 'external_state' | 'rewatch_or_state_correction' | null; episodes: EpisodeIdentity[]; total: number; offset: number; limit: number}
export type Viewing = {number: number} & ({run: Run; completion: null} | {run: null; completion: WatchRecord})
export interface Viewings {items: Viewing[]; total: number; offset: number; limit: number; loose_episode_count: number}
export type TimelineItem = ((WatchRecord & {item_type: 'record'; episode: EpisodeIdentity | null}) | (Baseline & {item_type: 'baseline'})) & {work: {id: string; bangumi_subject_id: number; name: string; name_cn: string; image_url: string | null}}
export interface Timeline {items: TimelineItem[]; total: number; unknown_total: number; limit: number; offset: number}
export type WatchAction = 'start' | 'rewatch' | 'pause' | 'resume' | 'finish' | 'abandon'
export interface HistoryResult {local_result: 'saved' | 'unchanged' | 'pending'; operation_id?: string; remote_operation_id?: string | null; remote_error?: string | null}
export interface HistoryOperation {id: string; kind: string; state: 'queued' | 'running' | 'succeeded' | 'failed' | 'uncertain'; local_result: 'saved' | 'unchanged' | 'pending' | null; error: {code: string; message: string} | null; episode_results: {episode_id: number; state: 'confirmed' | 'unchanged' | 'failed' | 'uncertain'; error_code: string | null}[]; work: Pick<WorkDetail, 'collection'> | null}

export interface HistoryCalendar {from_date: string; to_date: string; timezone: string; days: {date: string; record_count: number; work_count: number}[]}
