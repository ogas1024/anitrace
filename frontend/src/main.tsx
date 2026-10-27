import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'

import { WorkPage } from './pages/WorkPage'
import { AppShell } from './components/AppShell'
import { LibraryPage } from './pages/LibraryPage'
import { HistoryPage } from './pages/HistoryPage'
import { AuthBoundary } from './components/AuthBoundary'
import { LoginPage } from './pages/LoginPage'
import { SettingsPage } from './pages/SettingsPage'
import './theme.css'
import { AnimatePresence, LazyMotion, MotionConfig } from 'motion/react'
import { PageTransition } from './components/PageTransition'

const queryClient = new QueryClient()
const loadMotionFeatures = () => import('./components/motionFeatures').then(module => module.default)

function AnimatedRoutes() {
  const location = useLocation()
  return <AnimatePresence mode="wait" initial={false}>
    <PageTransition key={location.pathname}>
          <Routes location={location}>
            <Route path="/" element={<Navigate to="/library/watching" replace />} />
            <Route path="/library/:status" element={<LibraryPage />} />
            <Route path="/search" element={<LibraryPage search />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/subjects/:workId" element={<WorkPage />} />
            <Route path="*" element={<div className="page-message"><h1>这个页面不存在</h1><a className="button secondary" href="/">返回媒体墙</a></div>} />
          </Routes>
    </PageTransition>
  </AnimatePresence>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <LazyMotion features={loadMotionFeatures}><MotionConfig reducedMotion="user"><BrowserRouter>
        <AuthBoundary loginPage={<LoginPage />}>
        <AppShell>
          <AnimatedRoutes />
        </AppShell>
        </AuthBoundary>
      </BrowserRouter></MotionConfig></LazyMotion>
    </QueryClientProvider>
  </StrictMode>,
)
