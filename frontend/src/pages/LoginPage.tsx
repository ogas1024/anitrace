import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../auth'
import { Field, FieldGroup, FieldLabel } from '../components/ui/Field'
import appIcon from '../assets/anitrace-icon.png'

export function LoginPage() {
  const {signIn} = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const passwordInput = useRef<HTMLInputElement>(null)
  useEffect(() => { document.title = '登录 · AniTrace' }, [])
  return <main className="login-page">
    <div className="login-brand"><img src={appIcon} width={28} height={28} alt="" /><span>AniTrace</span></div>
    <section className="login-panel" aria-labelledby="login-title">
      <h1 id="login-title">回到你的收藏</h1><p className="muted">记录喜欢的作品，留一点时间给故事。</p>
      {new URLSearchParams(window.location.search).get("account") === "updated" && <p role="status">账号已更新，请使用新凭据登录。</p>}
      <form onSubmit={async event => {
        event.preventDefault()
        if (pending) return
        setPending(true); setError('')
        try { await signIn(username, password); setPassword('') }
        catch (reason) { setError(reason instanceof Error ? reason.message : '登录未完成，请重试。'); passwordInput.current?.focus() }
        finally { setPending(false) }
      }}>
        <FieldGroup><Field><FieldLabel htmlFor="username">账号</FieldLabel><Input id="username" name="username" autoComplete="username" autoFocus required maxLength={100} value={username} disabled={pending} onChange={event => setUsername(event.target.value)} />
        </Field><Field><FieldLabel htmlFor="password">密码</FieldLabel><Input ref={passwordInput} id="password" name="password" type="password" autoComplete="current-password" required maxLength={1024} value={password} disabled={pending} onChange={event => setPassword(event.target.value)} /></Field></FieldGroup>
        {error && <p className="notice error" role="alert">{error}</p>}
        <Button variant="default" className="button primary" type="submit" disabled={pending}>{pending ? '正在登录…' : '登录'}</Button>
      </form>
      <p className="login-hint">私人收藏，仅供本人访问</p>
    </section>
  </main>
}
