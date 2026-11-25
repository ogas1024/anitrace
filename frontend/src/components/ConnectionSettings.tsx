import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { Button } from './ui/Button'
import { DisclosureSummary } from './ui/DisclosureSummary'
import { Field, FieldGroup, FieldLabel } from './ui/Field'
import { Input } from './ui/Input'
import { Select } from './ui/Select'

interface Configuration {
  bangumi_in_settings: boolean
  bangumi_has_token: boolean
  bangumi_proxy_mode: 'deployment' | 'direct' | 'custom'
  emby_in_settings: boolean
  emby_base_url: string | null
}

const proxyModes = [
  {value: 'deployment', label: '跟随部署设置'},
  {value: 'direct', label: '关闭代理'},
  {value: 'custom', label: '自定义代理'},
]

function ConnectionForm({provider, config}: {provider: 'bangumi' | 'emby'; config: Configuration}) {
  const emby = provider === 'emby'
  const title = emby ? 'Emby' : 'Bangumi'
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState('')
  const [selectedMode, setSelectedMode] = useState<string | null>(null)
  const mode = selectedMode ?? config.bangumi_proxy_mode
  const [proxyDraft, setProxyDraft] = useState('')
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
        const token = fields.get('token')
        const body = emby ? {base_url: fields.get('base_url'), token} : {
          token: token || undefined,
          proxy_url: mode === 'custom' ? proxyDraft || undefined : mode === 'direct' ? '' : null,
        }
        const saved = await requestJson<{label: string}>(`/integrations/${provider}/credentials`,
          {method: 'PUT', body: JSON.stringify(body)})
        const input = form.elements.namedItem('token') as HTMLInputElement
        input.value = ''
        setProxyDraft('')
        setResult(`已验证并保存 · ${saved.label}`)
        await client.invalidateQueries()
        setSelectedMode(null)
      } catch (reason) { setError(reason instanceof Error ? reason.message : '连接未能保存。') }
      finally { setPending(false) }
    }}>
      <p className="subtle">{emby ? (config.emby_in_settings ? '当前使用设置页保存的连接。' : '当前使用部署配置。')
        : config.bangumi_has_token ? (config.bangumi_in_settings ? '当前令牌来自设置页。' : '当前令牌来自部署配置。') : '首次连接请填写访问令牌。'}
        保存前会核对{emby ? '服务器和媒体库权限' : 'Bangumi 账号'}。</p>
      <FieldGroup>
        {emby && <Field><FieldLabel htmlFor="emby-base-url">Emby 服务器地址</FieldLabel><Input id="emby-base-url" name="base_url" type="url" autoComplete="off" placeholder="https://emby.example.com" defaultValue={config.emby_base_url ?? ''} disabled={pending} required maxLength={2048} /></Field>}
        <Field><FieldLabel htmlFor={provider + '-token'}>{emby ? 'Emby API Key' : 'Bangumi 访问令牌'}</FieldLabel><Input id={provider + '-token'} name="token" type="password" autoComplete="new-password" required={emby || !config.bangumi_has_token} placeholder={!emby && config.bangumi_has_token ? '留空沿用当前令牌' : undefined} maxLength={8192} disabled={pending} /></Field>
        {!emby && <Field>
          <FieldLabel htmlFor="bangumi-proxy-mode">Bangumi 代理</FieldLabel>
          <Select id="bangumi-proxy-mode" value={mode} options={proxyModes} onValueChange={setSelectedMode} disabled={pending} />
        </Field>}
        {!emby && mode === 'custom' && <Field>
          <FieldLabel htmlFor="bangumi-proxy-url">HTTP(S) 代理地址</FieldLabel>
          <Input id="bangumi-proxy-url" type="password" autoComplete="new-password" spellCheck={false}
            value={proxyDraft} onChange={event => setProxyDraft(event.target.value)}
            placeholder={config.bangumi_proxy_mode === 'custom' ? '留空沿用当前代理' : 'http://proxy:7890'}
            required={config.bangumi_proxy_mode !== 'custom'} maxLength={2048} disabled={pending} />
        </Field>}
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
