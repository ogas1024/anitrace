import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import { AppShell } from '@/components/AppShell'
import { AuthGate } from '@/components/AuthGate'
import { ThemeProvider } from '@/components/ThemeProvider'
import { ToastProvider } from '@/components/Toast'
import { HistoryPage } from '@/pages/HistoryPage'
import { LibraryPage } from '@/pages/LibraryPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { WorkDetailPage } from '@/pages/WorkDetailPage'

export function createAppQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  })
}

export function AppRoutes() {
  const authQuery = useQuery({
    queryKey: ['auth-status'],
    queryFn: api.getAuthStatus,
    retry: false,
  })

  if (authQuery.isPending) {
    return (
      <div className="grid min-h-dvh place-items-center bg-[var(--bg)] text-sm text-[var(--muted)]">
        正在加载 AniTrace…
      </div>
    )
  }

  if (authQuery.isError) {
    return (
      <div className="grid min-h-dvh place-items-center bg-[var(--bg)] px-4 text-center text-sm text-[var(--error)]">
        无法连接到 AniTrace 后端服务，请检查服务是否已启动。
      </div>
    )
  }

  if (!authQuery.data.initialized || !authQuery.data.authenticated) {
    return <AuthGate initialized={authQuery.data.initialized} />
  }

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<Navigate to="/library/watching" replace />} />
        <Route path="/library/:status" element={<LibraryPage mode="library" />} />
        <Route path="/search" element={<LibraryPage mode="search" />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/works/:id" element={<WorkDetailPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/library/watching" replace />} />
      </Route>
    </Routes>
  )
}

const defaultQueryClient = createAppQueryClient()

export function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={defaultQueryClient}>
        <ToastProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
