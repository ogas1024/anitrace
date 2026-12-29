import * as React from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import anitraceIcon from '@/assets/anitrace-icon.png'
import { api, ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

interface AuthGateProps {
  initialized: boolean
}

export function AuthGate({ initialized }: AuthGateProps) {
  const queryClient = useQueryClient()
  const [username, setUsername] = React.useState('admin')
  const [password, setPassword] = React.useState('')
  const [confirmPassword, setConfirmPassword] = React.useState('')
  const [localError, setLocalError] = React.useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: async () => {
      if (!initialized) {
        if (password.length < 8) {
          throw new Error('管理员密码至少需要 8 位字符')
        }
        if (password !== confirmPassword) {
          throw new Error('两次输入的密码不一致')
        }
        return api.setupAdmin({ username: username.trim(), password })
      }
      return api.login({ username: username.trim(), password })
    },
    onSuccess: async () => {
      setLocalError(null)
      await queryClient.invalidateQueries({ queryKey: ['auth-status'] })
    },
    onError: (err) => {
      setLocalError(err instanceof ApiError || err instanceof Error ? err.message : '认证失败')
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setLocalError(null)
    mutation.mutate()
  }

  return (
    <div className="grid min-h-dvh place-items-center bg-[var(--bg)] px-4 py-10">
      <div className="w-full max-w-sm rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-7 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <img src={anitraceIcon} alt="" className="h-9 w-9 rounded-xl" />
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-[var(--fg)]">AniTrace</h1>
            <p className="text-xs text-[var(--muted)]">
              {initialized ? '登录你的个人追番前端' : '初始化单管理员账号'}
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="auth-username" className="block text-xs font-medium text-[var(--muted)]">
              用户名
            </label>
            <Input
              id="auth-username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              minLength={initialized ? 1 : 2}
              maxLength={64}
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="auth-password" className="block text-xs font-medium text-[var(--muted)]">
              密码
            </label>
            <Input
              id="auth-password"
              type="password"
              autoComplete={initialized ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={initialized ? 1 : 8}
              maxLength={128}
              placeholder={initialized ? '输入管理员密码' : '至少 8 位字符'}
            />
          </div>

          {!initialized ? (
            <div className="space-y-1.5">
              <label
                htmlFor="auth-confirm-password"
                className="block text-xs font-medium text-[var(--muted)]"
              >
                确认密码
              </label>
              <Input
                id="auth-confirm-password"
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                minLength={8}
                maxLength={128}
                placeholder="再次输入密码"
              />
            </div>
          ) : null}

          {localError ? (
            <p
              role="alert"
              className="rounded-xl bg-[var(--error-bg)] px-3.5 py-2.5 text-xs text-[var(--error)]"
            >
              {localError}
            </p>
          ) : null}

          <Button
            type="submit"
            variant="primary"
            size="lg"
            className="w-full"
            disabled={mutation.isPending}
          >
            {mutation.isPending ? '提交中…' : initialized ? '登录' : '创建管理员并进入'}
          </Button>
        </form>
      </div>
    </div>
  )
}
