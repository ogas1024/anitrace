import * as React from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { Icon, type IconName } from '@/components/Icon'
import { useTheme } from '@/components/ThemeProvider'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { formatDateTime, todayDateString, type BackupDocument } from '@/lib/domain'
import { cn } from '@/lib/utils'

type SettingsTab = 'services' | 'proxy' | 'display' | 'backup' | 'account'

const TABS: Array<{ id: SettingsTab; label: string; icon: IconName }> = [
  { id: 'services', label: '服务连接', icon: 'link' },
  { id: 'proxy', label: '出站代理', icon: 'globe' },
  { id: 'display', label: '界面与队列', icon: 'sliders' },
  { id: 'backup', label: '备份与恢复', icon: 'storage' },
  { id: 'account', label: 'Token 与账号', icon: 'shield' },
]

function isTab(val: string | null): val is SettingsTab {
  return Boolean(val && TABS.some((t) => t.id === val))
}

const JOB_STATE_LABEL: Record<string, { label: string; variant: 'muted' | 'accent' | 'ok' | 'error' }> = {
  queued: { label: '排队中', variant: 'muted' },
  running: { label: '执行中', variant: 'accent' },
  succeeded: { label: '已完成', variant: 'ok' },
  failed: { label: '失败', variant: 'error' },
}

export function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const { notify } = useToast()
  const { theme, setTheme } = useTheme()

  const activeTab: SettingsTab = isTab(searchParams.get('tab'))
    ? (searchParams.get('tab') as SettingsTab)
    : 'services'

  const setTab = (tab: SettingsTab) => {
    setSearchParams({ tab }, { replace: true })
  }

  // Queries
  const settingsQuery = useQuery({ queryKey: ['settings'], queryFn: api.getSettings })
  const bangumiQuery = useQuery({ queryKey: ['bangumi-status'], queryFn: api.getBangumiStatus })
  const embyQuery = useQuery({ queryKey: ['emby-status'], queryFn: api.getEmbyStatus })
  const tmdbQuery = useQuery({ queryKey: ['tmdb-status'], queryFn: api.getTMDBStatus })
  const jobsQuery = useQuery({
    queryKey: ['jobs'],
    enabled: activeTab === 'display',
    queryFn: () => api.listJobs(30),
  })
  const tokensQuery = useQuery({
    queryKey: ['api-tokens'],
    enabled: activeTab === 'account',
    queryFn: api.listAPITokens,
  })
  const embyLibrariesQuery = useQuery({
    queryKey: ['emby-libraries'],
    enabled: activeTab === 'services' && Boolean(embyQuery.data?.connected),
    queryFn: api.listEmbyLibraries,
  })
  const embyUsersQuery = useQuery({
    queryKey: ['emby-users'],
    enabled: activeTab === 'services' && Boolean(embyQuery.data?.connected),
    queryFn: api.listEmbyUsers,
  })

  // Bangumi form
  const [bgmToken, setBgmToken] = React.useState('')
  const [showBgmToken, setShowBgmToken] = React.useState(false)

  // Emby form (draft overrides fall back to latest server values)
  const [embyDraft, setEmbyDraft] = React.useState<{
    baseURL?: string
    libraryIDs?: string[]
    watchEnabled?: boolean
    watchUserID?: string
    pollMinutes?: string
  }>({})
  const [embyAPIKey, setEmbyAPIKey] = React.useState('')
  const [revealedWebhookSecret, setRevealedWebhookSecret] = React.useState<string | null>(null)

  const embyURL = embyDraft.baseURL ?? embyQuery.data?.base_url ?? ''
  const embyLibraryIDs = embyDraft.libraryIDs ?? embyQuery.data?.library_ids ?? []
  const embyWatchEnabled = embyDraft.watchEnabled ?? Boolean(embyQuery.data?.watch_sync_enabled)
  const embyWatchUserID = embyDraft.watchUserID ?? embyQuery.data?.watch_user_id ?? ''
  const embyPollMinutes = embyDraft.pollMinutes ?? String(embyQuery.data?.watch_poll_minutes || 5)

  // TMDB form
  const [tmdbKey, setTmdbKey] = React.useState('')

  // Proxy form (draft overrides fall back to latest server values)
  const [proxyURL, setProxyURL] = React.useState('')
  const [proxyDraft, setProxyDraft] = React.useState<{
    bangumi?: boolean
    scraper?: boolean
    tmdb?: boolean
  }>({})
  const proxyBangumi = proxyDraft.bangumi ?? Boolean(settingsQuery.data?.proxy.use_for_bangumi)
  const proxyScraper = proxyDraft.scraper ?? Boolean(settingsQuery.data?.proxy.use_for_scraper)
  const proxyTMDB = proxyDraft.tmdb ?? Boolean(settingsQuery.data?.proxy.use_for_tmdb)

  // Token & password forms
  const [tokenName, setTokenName] = React.useState('')
  const [tokenScope, setTokenScope] = React.useState<'read_only' | 'read_write'>('read_only')
  const [issuedPlainToken, setIssuedPlainToken] = React.useState<string | null>(null)
  const [curPassword, setCurPassword] = React.useState('')
  const [newPassword, setNewPassword] = React.useState('')
  const [restoreStatus, setRestoreStatus] = React.useState<string | null>(null)

  // Mutations
  const configureBangumiMut = useMutation({
    mutationFn: () => api.configureBangumi(bgmToken.trim()),
    onSuccess: async () => {
      setBgmToken('')
      notify('Bangumi 已连接并开始同步', 'success')
      await queryClient.invalidateQueries({ queryKey: ['bangumi-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '连接 Bangumi 失败', 'error'),
  })

  const disconnectBangumiMut = useMutation({
    mutationFn: api.disconnectBangumi,
    onSuccess: async () => {
      notify('已断开 Bangumi 连接', 'success')
      await queryClient.invalidateQueries({ queryKey: ['bangumi-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '断开失败', 'error'),
  })

  const triggerBangumiSyncMut = useMutation({
    mutationFn: api.triggerBangumiSync,
    onSuccess: async () => {
      notify('Bangumi 同步任务已入队', 'success')
      await queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '触发同步失败', 'error'),
  })

  const configureEmbyMut = useMutation({
    mutationFn: () =>
      api.configureEmby({
        base_url: embyURL.trim() || undefined,
        api_key: embyAPIKey.trim() || undefined,
        library_ids: embyLibraryIDs,
        watch_sync_enabled: embyWatchEnabled,
        watch_user_id: embyWatchUserID,
        watch_poll_minutes: Math.max(1, Number.parseInt(embyPollMinutes, 10) || 5),
      }),
    onSuccess: async (res) => {
      setEmbyAPIKey('')
      setEmbyDraft({})
      if (res.webhook_secret) {
        setRevealedWebhookSecret(res.webhook_secret)
      }
      notify('Emby 配置已保存', 'success')
      await queryClient.invalidateQueries({ queryKey: ['emby-status'] })
      await queryClient.invalidateQueries({ queryKey: ['emby-libraries'] })
      await queryClient.invalidateQueries({ queryKey: ['emby-users'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '保存 Emby 配置失败', 'error'),
  })

  const disconnectEmbyMut = useMutation({
    mutationFn: api.disconnectEmby,
    onSuccess: async () => {
      setRevealedWebhookSecret(null)
      notify('已断开 Emby 连接', 'success')
      await queryClient.invalidateQueries({ queryKey: ['emby-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '断开失败', 'error'),
  })

  const rotateWebhookMut = useMutation({
    mutationFn: api.rotateEmbyWebhookSecret,
    onSuccess: async (res) => {
      if (res.webhook_secret) setRevealedWebhookSecret(res.webhook_secret)
      notify('Webhook 密钥已轮换（请及时复制）', 'success')
      await queryClient.invalidateQueries({ queryKey: ['emby-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '轮换密钥失败', 'error'),
  })

  const triggerEmbySyncMut = useMutation({
    mutationFn: api.triggerEmbySync,
    onSuccess: async () => {
      notify('Emby 媒体库同步任务已入队', 'success')
      await queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '触发失败', 'error'),
  })

  const triggerEmbyWatchMut = useMutation({
    mutationFn: api.triggerEmbyWatchPoll,
    onSuccess: async () => {
      notify('Emby 播放轮询任务已入队', 'success')
      await queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '触发失败', 'error'),
  })

  const configureTMDBMut = useMutation({
    mutationFn: () => api.configureTMDB(tmdbKey.trim()),
    onSuccess: async () => {
      setTmdbKey('')
      notify('TMDB API Key 已保存', 'success')
      await queryClient.invalidateQueries({ queryKey: ['tmdb-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '保存 TMDB 失败', 'error'),
  })

  const disconnectTMDBMut = useMutation({
    mutationFn: api.disconnectTMDB,
    onSuccess: async () => {
      notify('已移除 TMDB API Key', 'success')
      await queryClient.invalidateQueries({ queryKey: ['tmdb-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '移除失败', 'error'),
  })

  const updateSettingsMut = useMutation({
    mutationFn: api.updateSettings,
    onSuccess: async () => {
      setProxyURL('')
      setProxyDraft({})
      notify('设置已保存', 'success')
      await queryClient.invalidateQueries({ queryKey: ['settings'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '保存设置失败', 'error'),
  })

  const createTokenMut = useMutation({
    mutationFn: () => api.createAPIToken({ name: tokenName.trim(), scope: tokenScope }),
    onSuccess: async (res) => {
      setTokenName('')
      setIssuedPlainToken(res.token)
      notify('API Token 已签发（明文仅展示一次）', 'success')
      await queryClient.invalidateQueries({ queryKey: ['api-tokens'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '签发 Token 失败', 'error'),
  })

  const revokeTokenMut = useMutation({
    mutationFn: (id: string) => api.revokeAPIToken(id),
    onSuccess: async () => {
      notify('API Token 已吊销', 'success')
      await queryClient.invalidateQueries({ queryKey: ['api-tokens'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '吊销失败', 'error'),
  })

  const changePasswordMut = useMutation({
    mutationFn: () =>
      api.changePassword({ current_password: curPassword, new_password: newPassword }),
    onSuccess: async () => {
      setCurPassword('')
      setNewPassword('')
      notify('密码已修改，请重新登录', 'success')
      await queryClient.invalidateQueries({ queryKey: ['auth-status'] })
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '修改密码失败', 'error'),
  })

  const logoutMut = useMutation({
    mutationFn: api.logout,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['auth-status'] })
    },
  })

  const exportMut = useMutation({
    mutationFn: api.exportBackup,
    onSuccess: (doc) => {
      const blob = new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `anitrace-backup-${todayDateString()}.json`
      a.click()
      URL.revokeObjectURL(url)
      notify(`已导出 ${doc.works.length} 部作品的 JSON 备份`, 'success')
    },
    onError: (e) => notify(e instanceof ApiError ? e.message : '导出失败', 'error'),
  })

  const restoreMut = useMutation({
    mutationFn: (doc: BackupDocument) => api.restoreBackup(doc),
    onSuccess: async (summary) => {
      const msg = `恢复完成：${summary.works_restored} 部作品、${summary.episodes_restored} 集章节、${summary.resource_notes_restored} 条资源备注、${summary.media_bindings_restored} 条绑定、${summary.footprints_restored} 条足迹`
      setRestoreStatus(msg)
      notify('JSON 备份已恢复', 'success')
      await queryClient.invalidateQueries()
    },
    onError: (e) => {
      const msg = e instanceof ApiError ? e.message : '恢复失败（需在空库执行）'
      setRestoreStatus(msg)
      notify(msg, 'error')
    },
  })

  const handleRestoreFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    try {
      const text = await file.text()
      const parsed = JSON.parse(text) as BackupDocument
      restoreMut.mutate(parsed)
    } catch {
      notify('JSON 文件格式无效', 'error')
    }
  }

  const copyText = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value)
      notify(`已复制${label}`, 'success')
    } catch {
      notify('浏览器未允许剪贴板复制，请手动复制', 'error')
    }
  }

  const bgm = bangumiQuery.data
  const emby = embyQuery.data
  const tmdb = tmdbQuery.data
  const settings = settingsQuery.data
  const embyLibraries = embyLibrariesQuery.data?.libraries ?? []
  const embyUsers = embyUsersQuery.data?.users ?? []
  const jobList = jobsQuery.data?.jobs ?? []
  const tokenList = tokensQuery.data?.tokens ?? []

  const webhookFullURL = emby
    ? `${window.location.origin}${emby.webhook_path}${
        revealedWebhookSecret ? `?token=${encodeURIComponent(revealedWebhookSecret)}` : ''
      }`
    : ''

  return (
    <div className="grid gap-6 md:grid-cols-[200px_minmax(0,1fr)]">
      {/* Sidebar / Mobile tabs */}
      <aside className="space-y-1">
        <h1 className="mb-3 px-2 text-lg font-semibold text-[var(--fg)]">设置</h1>
        <nav aria-label="设置分区" className="flex gap-1 overflow-x-auto pb-2 md:flex-col md:pb-0">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={cn(
                'inline-flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium transition-colors cursor-pointer',
                activeTab === t.id
                  ? 'bg-[var(--surface-raised)] text-[var(--fg)]'
                  : 'text-[var(--muted)] hover:bg-[var(--panel)] hover:text-[var(--fg)]',
              )}
            >
              <Icon name={t.icon} size={16} />
              <span>{t.label}</span>
            </button>
          ))}
        </nav>
      </aside>

      {/* Active section content */}
      <div className="min-w-0 space-y-5">
        {activeTab === 'services' ? (
          <>
            {/* Bangumi */}
            <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[var(--fg)]">Bangumi</h2>
                  <p className="text-xs text-[var(--muted)]">
                    使用官方 Personal Access Token 同步收藏与章节，凭据经 AES-256-GCM 加密存库
                  </p>
                </div>
                <Badge variant={bgm?.connected ? 'ok' : 'muted'}>
                  {bgm?.connected ? `已连接 · ${bgm.nickname || bgm.username}` : '未连接'}
                </Badge>
              </div>

              {bgm?.connected ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--input)] px-3.5 py-2.5 text-xs text-[var(--muted)]">
                  <span>上次同步：{formatDateTime(bgm.last_sync_at)}</span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="subtle"
                      disabled={triggerBangumiSyncMut.isPending}
                      onClick={() => triggerBangumiSyncMut.mutate()}
                    >
                      <Icon name="refresh" size={13} />
                      立即同步
                    </Button>
                    <Button
                      size="sm"
                      variant="destructive"
                      disabled={disconnectBangumiMut.isPending}
                      onClick={() => disconnectBangumiMut.mutate()}
                    >
                      断开
                    </Button>
                  </div>
                </div>
              ) : null}

              {bgm?.last_sync_error ? (
                <p className="rounded-xl bg-[var(--error-bg)] px-3 py-2 text-xs text-[var(--error)]">
                  最近同步错误：{bgm.last_sync_error}
                </p>
              ) : null}

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (!bgmToken.trim()) return
                  configureBangumiMut.mutate()
                }}
                className="space-y-2"
              >
                <div className="flex flex-wrap gap-2">
                  <div className="relative min-w-[220px] flex-1">
                    <Input
                      type={showBgmToken ? 'text' : 'password'}
                      autoComplete="off"
                      spellCheck={false}
                      value={bgmToken}
                      onChange={(e) => setBgmToken(e.target.value)}
                      placeholder={
                        bgm?.connected
                          ? '输入新 Access Token 以更新…'
                          : '粘贴 Bangumi Personal Access Token（通常为 40 位字符）…'
                      }
                      className="pr-10 font-mono text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => setShowBgmToken((v) => !v)}
                      aria-label={showBgmToken ? '隐藏 Token' : '显示 Token'}
                      title={showBgmToken ? '隐藏 Token' : '显示 Token'}
                      className="absolute top-1/2 right-2.5 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-md text-[var(--muted)] hover:text-[var(--fg)] cursor-pointer"
                    >
                      <Icon name={showBgmToken ? 'eyeOff' : 'watching'} size={15} />
                    </button>
                  </div>
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={!bgmToken.trim() || configureBangumiMut.isPending}
                  >
                    {configureBangumiMut.isPending
                      ? '校验中…'
                      : bgm?.connected
                        ? '更新 Token'
                        : '连接 Bangumi'}
                  </Button>
                </div>
                {bgmToken.trim().length > 0 ? (
                  <p className="text-[11px] text-[var(--muted)]">
                    当前输入 {bgmToken.trim().length} 个字符（Bangumi 个人令牌一般为 40 位字母数字，若包含多余前缀或换行请点击右侧眼睛图标核对）。
                  </p>
                ) : null}
              </form>
            </section>

            {/* Emby */}
            <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[var(--fg)]">Emby 媒体库与单向播放同步</h2>
                  <p className="text-xs text-[var(--muted)]">
                    内网直连只读同步库快照与 UserData.Played（绝不反向写回 Emby）
                  </p>
                </div>
                <Badge variant={emby?.connected ? 'ok' : 'muted'}>
                  {emby?.connected ? `已连接 · ${emby.server_name || 'Emby'}` : '未连接'}
                </Badge>
              </div>

              {emby?.connected ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--input)] px-3.5 py-2.5 text-xs text-[var(--muted)]">
                  <div className="space-y-0.5">
                    <div>库快照同步：{formatDateTime(emby.last_sync_at)}</div>
                    <div>播放状态轮询：{formatDateTime(emby.last_watch_poll_at)}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant="subtle"
                      disabled={triggerEmbySyncMut.isPending}
                      onClick={() => triggerEmbySyncMut.mutate()}
                    >
                      同步媒体库
                    </Button>
                    <Button
                      size="sm"
                      variant="subtle"
                      disabled={triggerEmbyWatchMut.isPending || !emby.watch_sync_enabled}
                      onClick={() => triggerEmbyWatchMut.mutate()}
                    >
                      立即拉取已播
                    </Button>
                    <Button
                      size="sm"
                      variant="destructive"
                      disabled={disconnectEmbyMut.isPending}
                      onClick={() => disconnectEmbyMut.mutate()}
                    >
                      断开
                    </Button>
                  </div>
                </div>
              ) : null}

              {emby?.last_sync_error ? (
                <p className="rounded-xl bg-[var(--error-bg)] px-3 py-2 text-xs text-[var(--error)]">
                  媒体库同步错误：{emby.last_sync_error}
                </p>
              ) : null}

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  configureEmbyMut.mutate()
                }}
                className="space-y-4"
              >
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label htmlFor="emby-url" className="block text-xs text-[var(--muted)]">
                      Emby 内网地址
                    </label>
                    <Input
                      id="emby-url"
                      value={embyURL}
                      onChange={(e) =>
                        setEmbyDraft((prev) => ({ ...prev, baseURL: e.target.value }))
                      }
                      placeholder="http://emby:8096"
                    />
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="emby-key" className="block text-xs text-[var(--muted)]">
                      Emby API Key
                    </label>
                    <Input
                      id="emby-key"
                      type="password"
                      autoComplete="off"
                      value={embyAPIKey}
                      onChange={(e) => setEmbyAPIKey(e.target.value)}
                      placeholder={emby?.connected ? '留空保持现有 API Key' : '输入 Emby API Key'}
                    />
                  </div>
                </div>

                {/* Authorized media libraries */}
                {emby?.connected && embyLibraries.length > 0 ? (
                  <div className="space-y-2">
                    <span className="block text-xs text-[var(--muted)]">参与同步的媒体库（不选默认全部）</span>
                    <div className="flex flex-wrap gap-2">
                      {embyLibraries.map((lib) => {
                        const checked = embyLibraryIDs.includes(lib.id)
                        return (
                          <button
                            key={lib.id}
                            type="button"
                            onClick={() =>
                              setEmbyDraft((prev) => ({
                                ...prev,
                                libraryIDs: embyLibraryIDs.includes(lib.id)
                                  ? embyLibraryIDs.filter((x) => x !== lib.id)
                                  : [...embyLibraryIDs, lib.id],
                              }))
                            }
                            className={cn(
                              'rounded-full px-3 py-1 text-xs transition-colors cursor-pointer',
                              checked
                                ? 'bg-[var(--accent)]/20 text-[var(--accent)] border border-[var(--accent)]/40'
                                : 'border border-[var(--line)] bg-[var(--input)] text-[var(--muted)]',
                            )}
                          >
                            {lib.name}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                ) : null}

                {/* Watch sync controls */}
                <div className="space-y-3 rounded-xl border border-[var(--line)] bg-[var(--input)] p-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-xs font-medium text-[var(--fg)]">启用单向播放同步</p>
                      <p className="text-[11px] text-[var(--muted)]">
                        首次开启自动建立基线防老记录刷屏；仅认 Played=true
                      </p>
                    </div>
                    <Switch
                      checked={embyWatchEnabled}
                      onCheckedChange={(checked) =>
                        setEmbyDraft((prev) => ({ ...prev, watchEnabled: checked }))
                      }
                      aria-label="启用单向播放同步"
                    />
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <label htmlFor="emby-user" className="block text-xs text-[var(--muted)]">
                        观看用户
                      </label>
                      {embyUsers.length > 0 ? (
                        <Select
                          id="emby-user"
                          value={embyWatchUserID}
                          onChange={(e) =>
                            setEmbyDraft((prev) => ({ ...prev, watchUserID: e.target.value }))
                          }
                        >
                          <option value="">请选择 Emby 用户</option>
                          {embyUsers.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.name}
                            </option>
                          ))}
                        </Select>
                      ) : (
                        <Input
                          id="emby-user"
                          value={embyWatchUserID}
                          onChange={(e) =>
                            setEmbyDraft((prev) => ({ ...prev, watchUserID: e.target.value }))
                          }
                          placeholder="连接 Emby 后可选用户"
                        />
                      )}
                    </div>

                    <div className="space-y-1">
                      <label htmlFor="emby-poll" className="block text-xs text-[var(--muted)]">
                        轮询间隔（分钟）
                      </label>
                      <Input
                        id="emby-poll"
                        type="number"
                        min={1}
                        max={1440}
                        value={embyPollMinutes}
                        onChange={(e) =>
                          setEmbyDraft((prev) => ({ ...prev, pollMinutes: e.target.value }))
                        }
                      />
                    </div>
                  </div>
                </div>

                <div className="flex justify-end">
                  <Button type="submit" variant="primary" disabled={configureEmbyMut.isPending}>
                    {configureEmbyMut.isPending ? '保存中…' : '保存 Emby 配置'}
                  </Button>
                </div>
              </form>

              {/* Webhook wakeup info */}
              {emby?.connected ? (
                <div className="space-y-2 border-t border-[var(--line)] pt-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium text-[var(--fg)]">Webhook 即时唤醒（可选）</span>
                    <Button
                      size="sm"
                      variant="subtle"
                      disabled={rotateWebhookMut.isPending}
                      onClick={() => rotateWebhookMut.mutate()}
                    >
                      轮换密钥
                    </Button>
                  </div>
                  <div className="flex items-center gap-2 rounded-xl bg-[var(--input)] px-3 py-2 font-mono text-[11px] text-[var(--muted)]">
                    <span className="min-w-0 flex-1 truncate">{webhookFullURL}</span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void copyText(webhookFullURL, 'Webhook 地址')}
                    >
                      <Icon name="copy" size={13} />
                    </Button>
                  </div>
                  {revealedWebhookSecret ? (
                    <p className="text-[11px] text-[var(--warn)]">
                      上方 URL 已附带最新明文密钥（仅本次可见），也可通过 Header `X-Emby-Webhook-Secret` 传入。
                    </p>
                  ) : (
                    <p className="text-[11px] text-[var(--subtle)]">
                      Webhook 密钥已加密保存；如需查看新密钥请点击「轮换密钥」。
                    </p>
                  )}
                </div>
              ) : null}
            </section>

            {/* Optional TMDB */}
            <section className="space-y-3 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[var(--fg)]">TMDB（可选）</h2>
                  <p className="text-xs text-[var(--muted)]">
                    内置 Fribb+Wikidata 映射未命中时的补充查询，不配置也可正常运行
                  </p>
                </div>
                <Badge variant={tmdb?.configured ? 'ok' : 'muted'}>
                  {tmdb?.configured ? '已配置' : '未配置'}
                </Badge>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (!tmdbKey.trim()) return
                  configureTMDBMut.mutate()
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  type="password"
                  autoComplete="off"
                  value={tmdbKey}
                  onChange={(e) => setTmdbKey(e.target.value)}
                  placeholder="粘贴 TMDB v3 API Key 或 Read Access Token…"
                  className="min-w-[220px] flex-1"
                />
                <Button
                  type="submit"
                  variant="primary"
                  disabled={!tmdbKey.trim() || configureTMDBMut.isPending}
                >
                  保存
                </Button>
                {tmdb?.configured ? (
                  <Button
                    variant="destructive"
                    disabled={disconnectTMDBMut.isPending}
                    onClick={() => disconnectTMDBMut.mutate()}
                  >
                    移除
                  </Button>
                ) : null}
              </form>
            </section>
          </>
        ) : null}

        {activeTab === 'proxy' ? (
          <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
            <div>
              <h2 className="text-base font-semibold text-[var(--fg)]">统一出站代理</h2>
              <p className="mt-0.5 text-xs text-[var(--muted)]">
                支持 HTTP / HTTPS / SOCKS5 代理地址，按服务勾选分流；Emby 始终直连内网不走代理
              </p>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault()
                updateSettingsMut.mutate({
                  proxy: {
                    ...(proxyURL.trim() ? { url: proxyURL.trim() } : {}),
                    use_for_bangumi: proxyBangumi,
                    use_for_scraper: proxyScraper,
                    use_for_tmdb: proxyTMDB,
                  },
                })
              }}
              className="space-y-4"
            >
              <div className="space-y-1.5">
                <label htmlFor="proxy-url" className="block text-xs text-[var(--muted)]">
                  代理地址 {settings?.has_proxy_url ? `（当前已保存：${settings.proxy.url}）` : '（未设置）'}
                </label>
                <Input
                  id="proxy-url"
                  value={proxyURL}
                  onChange={(e) => setProxyURL(e.target.value)}
                  placeholder="http://127.0.0.1:7890 或 socks5://host:1080（留空保持现有）"
                />
              </div>

              <div className="space-y-3 rounded-xl border border-[var(--line)] bg-[var(--input)] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-[var(--fg)]">Bangumi API 走代理</span>
                  <Switch
                    checked={proxyBangumi}
                    onCheckedChange={(checked) =>
                      setProxyDraft((prev) => ({ ...prev, bangumi: checked }))
                    }
                    aria-label="Bangumi API 走代理"
                  />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-[var(--fg)]">资源站单页抓取（dmhy / Mikan / Nyaa）走代理</span>
                  <Switch
                    checked={proxyScraper}
                    onCheckedChange={(checked) =>
                      setProxyDraft((prev) => ({ ...prev, scraper: checked }))
                    }
                    aria-label="资源站走代理"
                  />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-[var(--fg)]">TMDB API 走代理</span>
                  <Switch
                    checked={proxyTMDB}
                    onCheckedChange={(checked) =>
                      setProxyDraft((prev) => ({ ...prev, tmdb: checked }))
                    }
                    aria-label="TMDB API 走代理"
                  />
                </div>
              </div>

              <div className="flex flex-wrap justify-between gap-2">
                {settings?.has_proxy_url ? (
                  <Button
                    variant="destructive"
                    disabled={updateSettingsMut.isPending}
                    onClick={() =>
                      updateSettingsMut.mutate({
                        proxy: {
                          url: '',
                          use_for_bangumi: false,
                          use_for_scraper: false,
                          use_for_tmdb: false,
                        },
                      })
                    }
                  >
                    清空代理地址
                  </Button>
                ) : (
                  <span />
                )}
                <Button type="submit" variant="primary" disabled={updateSettingsMut.isPending}>
                  保存代理设置
                </Button>
              </div>
            </form>
          </section>
        ) : null}

        {activeTab === 'display' ? (
          <>
            <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <h2 className="text-base font-semibold text-[var(--fg)]">界面偏好</h2>

              <div className="flex items-center justify-between gap-4">
                <div>
                  <p className="text-sm text-[var(--fg)]">展示 Bangumi 评分与排名</p>
                  <p className="text-xs text-[var(--muted)]">默认关闭，保持纯净无噪音体验</p>
                </div>
                <Switch
                  checked={Boolean(settings?.show_bangumi_rating)}
                  disabled={updateSettingsMut.isPending}
                  onCheckedChange={(checked) =>
                    updateSettingsMut.mutate({ show_bangumi_rating: checked })
                  }
                  aria-label="展示 Bangumi 评分与排名"
                />
              </div>

              <div className="flex items-center justify-between gap-4 border-t border-[var(--line)] pt-4">
                <div>
                  <p className="text-sm text-[var(--fg)]">主题外观</p>
                  <p className="text-xs text-[var(--muted)]">默认深色石墨，可随时切换浅色</p>
                </div>
                <div className="flex gap-1.5">
                  <Button
                    size="sm"
                    variant={theme === 'dark' ? 'primary' : 'secondary'}
                    onClick={() => setTheme('dark')}
                  >
                    深色
                  </Button>
                  <Button
                    size="sm"
                    variant={theme === 'light' ? 'primary' : 'secondary'}
                    onClick={() => setTheme('light')}
                  >
                    浅色
                  </Button>
                </div>
              </div>
            </section>

            <section className="space-y-3 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold text-[var(--fg)]">异步队列状态</h2>
                  <p className="text-xs text-[var(--muted)]">
                    SQLite 持久化 Worker Queue 最近 30 条后台任务
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void jobsQuery.refetch()}
                  disabled={jobsQuery.isFetching}
                >
                  <Icon name="refresh" size={14} />
                  刷新
                </Button>
              </div>

              {jobsQuery.isPending ? (
                <p className="text-xs text-[var(--muted)]">加载任务队列…</p>
              ) : jobList.length > 0 ? (
                <div className="space-y-2">
                  {jobList.map((job) => {
                    const meta = JOB_STATE_LABEL[job.state] ?? {
                      label: job.state,
                      variant: 'muted' as const,
                    }
                    return (
                      <div
                        key={job.id}
                        className="rounded-xl bg-[var(--input)] px-3.5 py-2.5 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-medium text-[var(--fg)]">
                              {job.kind}
                            </span>
                            <Badge variant={meta.variant}>{meta.label}</Badge>
                            <span className="text-[var(--subtle)]">
                              尝试 {job.attempts}/{job.max_attempts}
                            </span>
                          </div>
                          <span className="text-[var(--subtle)]">
                            {formatDateTime(job.updated_at)}
                          </span>
                        </div>
                        {job.last_error ? (
                          <p className="mt-1 break-all text-[var(--error)]">{job.last_error}</p>
                        ) : null}
                      </div>
                    )
                  })}
                </div>
              ) : (
                <p className="text-xs text-[var(--muted)]">暂无后台队列记录。</p>
              )}
            </section>
          </>
        ) : null}

        {activeTab === 'backup' ? (
          <section className="space-y-5 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
            <div>
              <h2 className="text-base font-semibold text-[var(--fg)]">全量 JSON 备份与恢复</h2>
              <p className="mt-0.5 text-xs text-[var(--muted)]">
                导出作品、章节、资源备注、手动/自动绑定与观看足迹，严格排除所有凭据、密码哈希、Session 与 API Token。
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant="primary"
                disabled={exportMut.isPending}
                onClick={() => exportMut.mutate()}
              >
                <Icon name="download" size={15} />
                {exportMut.isPending ? '导出中…' : '导出 JSON 备份'}
              </Button>

              <label className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-lg border border-[var(--line)] bg-[var(--surface-raised)] px-4 text-sm font-medium text-[var(--fg)] hover:bg-[var(--surface-hover)]">
                <Icon name="upload" size={15} />
                <span>{restoreMut.isPending ? '恢复中…' : '从 JSON 恢复（仅空库）'}</span>
                <input
                  type="file"
                  accept="application/json,.json"
                  onChange={(e) => void handleRestoreFile(e)}
                  disabled={restoreMut.isPending}
                  className="sr-only"
                />
              </label>
            </div>

            {restoreStatus ? (
              <p className="rounded-xl bg-[var(--input)] px-3.5 py-2.5 text-xs text-[var(--fg)]">
                {restoreStatus}
              </p>
            ) : null}
          </section>
        ) : null}

        {activeTab === 'account' ? (
          <>
            {/* API Tokens */}
            <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <div>
                <h2 className="text-base font-semibold text-[var(--fg)]">API Token（CLI / MCP）</h2>
                <p className="mt-0.5 text-xs text-[var(--muted)]">
                  用于本机 `anitrace` CLI 与 `anitrace mcp --stdio` 透传桥接；明文仅在创建时显示一次
                </p>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (!tokenName.trim()) return
                  createTokenMut.mutate()
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  value={tokenName}
                  onChange={(e) => setTokenName(e.target.value)}
                  placeholder="令牌名称（例如 MacBook-MCP）"
                  className="min-w-[180px] flex-1"
                />
                <Select
                  aria-label="令牌权限"
                  value={tokenScope}
                  onChange={(e) => setTokenScope(e.target.value as 'read_only' | 'read_write')}
                  className="w-36"
                >
                  <option value="read_only">只读 (read_only)</option>
                  <option value="read_write">读写 (read_write)</option>
                </Select>
                <Button
                  type="submit"
                  variant="primary"
                  disabled={!tokenName.trim() || createTokenMut.isPending}
                >
                  <Icon name="key" size={14} />
                  签发
                </Button>
              </form>

              {issuedPlainToken ? (
                <div className="space-y-2 rounded-xl border border-[var(--warn)]/40 bg-[var(--warn-bg)] p-3.5 text-xs">
                  <p className="font-medium text-[var(--warn)]">请立即复制保存，关闭后无法再次查看：</p>
                  <div className="flex items-center gap-2 rounded-lg bg-[var(--panel)] px-3 py-2 font-mono text-[var(--fg)]">
                    <span className="min-w-0 flex-1 break-all">{issuedPlainToken}</span>
                    <Button
                      size="sm"
                      variant="subtle"
                      onClick={() => void copyText(issuedPlainToken, 'API Token')}
                    >
                      <Icon name="copy" size={13} />
                      复制
                    </Button>
                  </div>
                </div>
              ) : null}

              {tokenList.length > 0 ? (
                <ul className="space-y-2">
                  {tokenList.map((tok) => (
                    <li
                      key={tok.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--input)] px-3.5 py-2.5 text-xs"
                    >
                      <div className="space-y-0.5">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-[var(--fg)]">{tok.name}</span>
                          <Badge variant={tok.scope === 'read_write' ? 'accent' : 'muted'}>
                            {tok.scope}
                          </Badge>
                          {tok.revoked_at ? <Badge variant="error">已吊销</Badge> : null}
                        </div>
                        <p className="text-[11px] text-[var(--subtle)]">
                          前缀 {tok.token_prefix}… · 创建于 {formatDateTime(tok.created_at)}
                        </p>
                      </div>
                      {!tok.revoked_at ? (
                        <Button
                          size="sm"
                          variant="destructive"
                          disabled={revokeTokenMut.isPending}
                          onClick={() => revokeTokenMut.mutate(tok.id)}
                        >
                          吊销
                        </Button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[var(--muted)]">尚未签发任何 API Token。</p>
              )}
            </section>

            {/* Admin Password & Logout */}
            <section className="space-y-4 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
              <h2 className="text-base font-semibold text-[var(--fg)]">管理员密码与会话</h2>

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  changePasswordMut.mutate()
                }}
                className="grid gap-3 sm:grid-cols-2"
              >
                <Input
                  type="password"
                  value={curPassword}
                  onChange={(e) => setCurPassword(e.target.value)}
                  placeholder="当前密码"
                  required
                />
                <Input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="新密码（至少 8 位）"
                  minLength={8}
                  required
                />
                <div className="flex flex-wrap items-center justify-between gap-2 sm:col-span-2">
                  <Button
                    variant="destructive"
                    disabled={logoutMut.isPending}
                    onClick={() => logoutMut.mutate()}
                  >
                    <Icon name="logout" size={14} />
                    退出登录
                  </Button>
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={!curPassword || newPassword.length < 8 || changePasswordMut.isPending}
                  >
                    修改密码
                  </Button>
                </div>
              </form>
            </section>
          </>
        ) : null}
      </div>
    </div>
  )
}
