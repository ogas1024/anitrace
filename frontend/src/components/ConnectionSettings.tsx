import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { Button } from './ui/Button'
import { DisclosureSummary } from './ui/DisclosureSummary'
import { Field, FieldGroup, FieldLabel } from './ui/Field'
import { Input } from './ui/Input'

interface Configuration {bangumi_in_settings: boolean; emby_in_settings: boolean; emby_base_url: string | null}

function ConnectionForm({provider, config}: {provider: 'bangumi' | 'emby'; config: Configuration}) {
  const emby = provider === 'emby'
  const title = emby ? 'Emby' : 'Bangumi'
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState('')
  return <details><DisclosureSummary>配置 {title} 连接</DisclosureSummary>
    <form className="settings-editor" onSubmit={async event => {
      event.preventDefault()
      if (pending) return
      const form = event.currentTarget
      const fields = new FormData(form)
      setPending(true)
      setError('')
      setResult('')
      try {
        const body = emby ? {base_url: fields.get('base_url'), token: fields.get('token')} : {token: fields.get('token')}
        const saved = await requestJson<{label: string}>(`/integrations/${provider}/credentials`,
          {method: 'PUT', body: JSON.stringify(body)})
        const input = form.elements.namedItem('token') as HTMLInputElement
        input.value = ''
        setResult(`已验证并保存 · ${saved.label}`)
        await client.invalidateQueries()
      } catch (reason) { setError(reason instanceof Error ? reason.message : '连接未能保存。') }
      finally { setPending(false) }
    }}>
      <p className="subtle">{config[emby ? 'emby_in_settings' : 'bangumi_in_settings'] ? '当前使用设置页保存的连接。' : '当前使用部署配置。'}保存前会核对{emby ? '服务器和媒体库权限' : 'Bangumi 账号'}。</p>
      <FieldGroup>
        {emby && <Field><FieldLabel htmlFor="emby-base-url">Emby 服务器地址</FieldLabel><Input id="emby-base-url" name="base_url" type="url" autoComplete="off" placeholder="https://emby.example.com" defaultValue={config.emby_base_url ?? ''} disabled={pending} required maxLength={2048} /></Field>}
        <Field><FieldLabel htmlFor={provider + '-token'}>{emby ? 'Emby API Key' : 'Bangumi 访问令牌'}</FieldLabel><Input id={provider + '-token'} name="token" type="password" autoComplete="new-password" required maxLength={8192} disabled={pending} /></Field>
      </FieldGroup>
      {error && <p className="notice error" role="alert">{error}</p>}
      {result && <p role="status">{result}</p>}
      <Button type="submit" disabled={pending}>{pending ? '正在验证…' : '验证并保存'}</Button>
    </form>
  </details>
}

export function ConnectionSettings({provider}: {provider: 'bangumi' | 'emby'}) {
  const config = useQuery({queryKey: ['connection-configuration'], retry: false,
    queryFn: ({signal}) => requestJson<Configuration>('/integrations/configuration', {signal})})
  if (config.isError) return <p className="notice error" role="alert">{config.error.message}</p>
  if (!config.data) return <p role="status">正在读取连接配置…</p>
  return <ConnectionForm provider={provider} config={config.data} />
}
