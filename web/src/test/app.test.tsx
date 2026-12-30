import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { AppRoutes, createAppQueryClient } from '@/App'
import { ThemeProvider } from '@/components/ThemeProvider'
import { ToastProvider } from '@/components/Toast'
import { api } from '@/api/client'
import {
  buildBangumiURL,
  buildResourceSearchLinks,
  buildTMDBURL,
  displayTitle,
} from '@/lib/domain'

function renderAt(initialEntry: string) {
  const client = createAppQueryClient()
  return render(
    <ThemeProvider>
      <QueryClientProvider client={client}>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialEntry]}>
            <AppRoutes />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>,
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
})

describe('domain helpers', () => {
  it('prefers name_cn over name without mutating punctuation', () => {
    expect(displayTitle({ name: 'Sousou no Frieren', name_cn: '葬送的芙莉莲！' })).toBe(
      '葬送的芙莉莲！',
    )
    expect(displayTitle({ name: 'Bocchi the Rock!', name_cn: '' })).toBe('Bocchi the Rock!')
  })

  it('builds valid Bangumi, TMDB, and resource search URLs', () => {
    expect(buildBangumiURL(400602)).toBe('https://bgm.tv/subject/400602')
    expect(buildTMDBURL('tv:209867:season:1')).toBe(
      'https://www.themoviedb.org/tv/209867/season/1',
    )
    expect(buildTMDBURL('movie:129')).toBe('https://www.themoviedb.org/movie/129')
    const links = buildResourceSearchLinks('葬送的芙莉莲')
    expect(links.map((l) => l.name)).toEqual(['动漫花园', '蜜柑计划', 'Nyaa'])
  })
})

describe('AniTrace 4-page web flows', () => {
  it('renders admin setup gate when uninitialized', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: false,
      authenticated: false,
    })

    renderAt('/')
    expect(await screen.findByText('初始化单管理员账号')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '创建管理员并进入' })).toBeInTheDocument()
  })

  it('renders collection wall and performs 0ms optimistic status switch', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: true,
      authenticated: true,
      principal: { kind: 'session', username: 'admin', scope: 'read_write' },
    })
    vi.spyOn(api, 'getBangumiStatus').mockResolvedValue({
      connected: true,
      initial_sync_done: true,
      write_paused: false,
    })
    vi.spyOn(api, 'getSettings').mockResolvedValue({
      show_bangumi_rating: false,
      has_proxy_url: false,
      proxy: { url: '', use_for_bangumi: false, use_for_scraper: false, use_for_tmdb: false },
    })
    vi.spyOn(api, 'listWorks').mockResolvedValue({
      items: [
        {
          id: 'wrk_1',
          bangumi_subject_id: 400602,
          name: 'Sousou no Frieren',
          name_cn: '葬送的芙莉莲',
          image_url: '',
          summary: '',
          air_date: '2023-09-29',
          total_episodes: 28,
          watched_episodes: 27,
          status: 'watching',
          media_status: 'missing',
          created_at: '2026-01-01T00:00:00Z',
          updated_at: '2026-01-01T00:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 24,
    })
    const setStatusSpy = vi.spyOn(api, 'setWorkStatus').mockResolvedValue({
      id: 'wrk_1',
      bangumi_subject_id: 400602,
      name: 'Sousou no Frieren',
      name_cn: '葬送的芙莉莲',
      image_url: '',
      summary: '',
      air_date: '2023-09-29',
      total_episodes: 28,
      watched_episodes: 27,
      status: 'completed',
      media_status: 'missing',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    })

    const user = userEvent.setup()
    renderAt('/library/watching')

    expect(await screen.findByRole('link', { name: '葬送的芙莉莲' })).toBeInTheDocument()
    expect(screen.getAllByText('未入库').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: '标看过' }))
    await waitFor(() => expect(setStatusSpy).toHaveBeenCalledWith('wrk_1', 'completed'))
  })

  it('preserves CJK IME composition in topbar search and syncs after compositionend', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: true,
      authenticated: true,
      principal: { kind: 'session', username: 'admin', scope: 'read_write' },
    })
    vi.spyOn(api, 'getBangumiStatus').mockResolvedValue({
      connected: true,
      initial_sync_done: true,
      write_paused: false,
    })
    vi.spyOn(api, 'getSettings').mockResolvedValue({
      show_bangumi_rating: false,
      has_proxy_url: false,
      proxy: { url: '', use_for_bangumi: false, use_for_scraper: false, use_for_tmdb: false },
    })
    const listWorksSpy = vi.spyOn(api, 'listWorks').mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 24,
    })

    renderAt('/library/watching')
    const searchInput = (await screen.findAllByLabelText('搜索动画'))[0]
    await waitFor(() => expect(listWorksSpy).toHaveBeenCalledTimes(1))

    fireEvent.compositionStart(searchInput)
    fireEvent.change(searchInput, { target: { value: 'fulilian' } })
    // Must not trigger remote/URL query while IME is composing.
    expect(searchInput).toHaveValue('fulilian')
    expect(listWorksSpy).toHaveBeenCalledTimes(1)

    fireEvent.change(searchInput, { target: { value: '芙莉莲' } })
    fireEvent.compositionEnd(searchInput, { target: { value: '芙莉莲' } })
    await waitFor(() =>
      expect(listWorksSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ status: 'watching', q: '芙莉莲' }),
      ),
    )
  })

  it('renders settings tabs for services, proxy, backup, and API tokens', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: true,
      authenticated: true,
      principal: { kind: 'session', username: 'admin', scope: 'read_write' },
    })
    vi.spyOn(api, 'getBangumiStatus').mockResolvedValue({
      connected: true,
      username: 'ogas',
      nickname: 'Ogas',
      initial_sync_done: true,
      write_paused: false,
    })
    vi.spyOn(api, 'getEmbyStatus').mockResolvedValue({
      connected: false,
      library_ids: [],
      watch_sync_enabled: false,
      watch_baseline_done: false,
      watch_poll_minutes: 5,
      has_webhook_secret: false,
      webhook_path: '/api/v1/integrations/emby/webhook',
      last_sync_ok: false,
    })
    vi.spyOn(api, 'getTMDBStatus').mockResolvedValue({ configured: false })
    vi.spyOn(api, 'getSettings').mockResolvedValue({
      show_bangumi_rating: false,
      has_proxy_url: true,
      proxy: {
        url: 'http://***@proxy.local:7890',
        use_for_bangumi: true,
        use_for_scraper: true,
        use_for_tmdb: false,
      },
    })

    const user = userEvent.setup()
    renderAt('/settings')

    expect(await screen.findByText('已连接 · Ogas')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '出站代理' }))
    expect(await screen.findByText('统一出站代理')).toBeInTheDocument()
    expect(screen.getByLabelText('Bangumi API 走代理')).toHaveAttribute('aria-checked', 'true')
  })

  it('renders folded footprints timeline and annual summary on /history', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: true,
      authenticated: true,
      principal: { kind: 'session', username: 'admin', scope: 'read_write' },
    })
    vi.spyOn(api, 'getBangumiStatus').mockResolvedValue({
      connected: true,
      initial_sync_done: true,
      write_paused: false,
    })
    vi.spyOn(api, 'listFootprints').mockResolvedValue({
      available_years: [2026],
      summary: {
        year: 2026,
        works_completed: 18,
        episodes_watched: 214,
        active_days: 64,
      },
      groups: [
        {
          occurred_date: '2026-03-20',
          work_id: 'wrk_1',
          work_name: 'Sousou no Frieren',
          work_name_cn: '葬送的芙莉莲',
          work_image_url: '',
          episode_label: 'EP 1–12',
          work_completed: true,
          summary: 'EP 1–12 · 已看完',
          episode_count: 12,
          latest_occurred_at: '2026-03-20T22:00:00Z',
          items: [
            {
              id: 'fp_1',
              work_id: 'wrk_1',
              kind: 'work_completed',
              occurred_date: '2026-03-20',
              occurred_at: '2026-03-20T22:00:00Z',
              source: 'web',
              created_at: '2026-03-20T22:00:00Z',
            },
          ],
        },
      ],
    })

    renderAt('/history')

    expect(await screen.findByText('2026 年看完')).toBeInTheDocument()
    expect(screen.getByText('EP 1–12 · 已看完')).toBeInTheDocument()
  })

  it('renders work detail completion prompt and episode grid on /works/:id', async () => {
    vi.spyOn(api, 'getAuthStatus').mockResolvedValue({
      initialized: true,
      authenticated: true,
      principal: { kind: 'session', username: 'admin', scope: 'read_write' },
    })
    vi.spyOn(api, 'getBangumiStatus').mockResolvedValue({
      connected: true,
      initial_sync_done: true,
      write_paused: false,
    })
    vi.spyOn(api, 'getSettings').mockResolvedValue({
      show_bangumi_rating: false,
      has_proxy_url: false,
      proxy: { url: '', use_for_bangumi: false, use_for_scraper: false, use_for_tmdb: false },
    })
    vi.spyOn(api, 'getWorkDetail').mockResolvedValue({
      work: {
        id: 'wrk_1',
        bangumi_subject_id: 400602,
        name: 'Sousou no Frieren',
        name_cn: '葬送的芙莉莲',
        image_url: '',
        summary: '勇者一行打倒魔王之后的旅途故事。',
        air_date: '2023-09-29',
        total_episodes: 1,
        watched_episodes: 1,
        status: 'watching',
        media_status: 'in_library',
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
      episodes: [
        {
          id: 'ep_1',
          work_id: 'wrk_1',
          bangumi_episode_id: 1001,
          ep_type: 0,
          sort: 1,
          name: 'The Journeys End',
          name_cn: '冒险的终点',
          air_date: '2023-09-29',
          status: 'completed',
          updated_at: '2026-01-01T00:00:00Z',
        },
      ],
      resource: {
        source_url: null,
        source_title: null,
        note: '',
        updated_at: null,
        tags: {
          release_groups: [],
          resolution: null,
          source: null,
          video_codec: null,
          video_bit_depth: null,
          audio_codecs: [],
          subtitle_languages: [],
          subtitle_types: [],
        },
      },
      media_bindings: [],
      main_episodes_total: 1,
      main_episodes_watched: 1,
      all_main_episodes_watched: true,
    })

    renderAt('/works/wrk_1')

    expect(
      await screen.findByText('全部正篇章节已看完，要将这部作品标为「看过」吗？'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '标为看过' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '关联 Emby' })).toBeInTheDocument()
  })
})
