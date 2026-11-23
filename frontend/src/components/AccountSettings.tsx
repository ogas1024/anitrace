import { useState } from 'react'
import { requestJson } from '../api/client'
import { Button } from './ui/Button'
import { DisclosureSummary } from './ui/DisclosureSummary'
import { Field, FieldGroup, FieldLabel } from './ui/Field'
import { Input } from './ui/Input'

export function AccountSettings() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  return <details><DisclosureSummary>修改用户名或密码</DisclosureSummary>
    <form className="settings-editor" onSubmit={async event => {
      event.preventDefault()
      if (pending) return
      const fields = new FormData(event.currentTarget)
      const username = String(fields.get('username'))
      const password = String(fields.get('password'))
      if (!username && !password) { setError('请填写新用户名或新密码。'); return }
      if (password !== fields.get('confirmation')) { setError('两次输入的新密码不一致。'); return }
      setPending(true)
      setError('')
      try {
        await requestJson<void>('/auth/account', {method: 'PUT', body: JSON.stringify({
          current_password: fields.get('current'), new_username: username || null, new_password: password || null,
        })})
        const query = new URLSearchParams({account: 'updated', next: '/settings?section=account'})
        window.location.replace('/login?' + query)
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : '未能保存账号。')
        setPending(false)
      }
    }}>
      <p className="subtle">只填写要修改的项目。保存后，所有设备都需要重新登录。</p>
      <FieldGroup>
        <Field><FieldLabel htmlFor="account-username">新用户名</FieldLabel><Input id="account-username" name="username" autoComplete="username" maxLength={100} disabled={pending} /></Field>
        <Field><FieldLabel htmlFor="account-password">新密码（至少 12 字符）</FieldLabel><Input id="account-password" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={1024} disabled={pending} /></Field>
        <Field><FieldLabel htmlFor="account-confirm">确认新密码</FieldLabel><Input id="account-confirm" name="confirmation" type="password" autoComplete="new-password" maxLength={1024} disabled={pending} /></Field>
        <Field><FieldLabel htmlFor="account-current">当前密码</FieldLabel><Input id="account-current" name="current" type="password" autoComplete="current-password" required maxLength={1024} disabled={pending} /></Field>
      </FieldGroup>
      {error && <p role="alert" className="notice error">{error}</p>}
      <Button type="submit" disabled={pending}>{pending ? '正在保存…' : '保存账号修改'}</Button>
    </form>
  </details>
}
