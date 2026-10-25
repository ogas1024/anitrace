import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { WorkPage } from './pages/WorkPage'
import { AppShell } from './components/AppShell'
import { LibraryPage } from './pages/LibraryPage'
import { AuthBoundary } from './components/AuthBoundary'
import { LoginPage } from './pages/LoginPage'
import { ConnectionPage } from './pages/ConnectionPage'
import { SettingsPage } from './pages/SettingsPage'
import { isDemoMode } from './api/mode'
import './style.css'

const queryClient = new QueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthBoundary loginPage={<LoginPage />}>
        <AppShell>
          <Routes>
            <Route path="/" element={<Navigate to="/library/watching" replace />} />
            <Route path="/library/:status" element={isDemoMode ? <LibraryPage /> : <ConnectionPage />} />
            <Route path="/search" element={isDemoMode ? <LibraryPage search /> : <ConnectionPage />} />
            {!isDemoMode && <Route path="/settings" element={<SettingsPage />} />}
            <Route path="/subjects/:workId" element={<WorkPage />} />
            <Route path="*" element={<div className="page-message"><h1>这个页面不存在</h1><a className="button secondary" href="/">返回媒体墙</a></div>} />
          </Routes>
        </AppShell>
        </AuthBoundary>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
