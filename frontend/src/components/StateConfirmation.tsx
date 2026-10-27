import { Button } from './ui/Button'
import { useEffect, useId, useRef } from 'react'
import type { CollectionStatus, WorkCard } from '../api/types'
import { trapDialogFocus } from './dialogFocus'
import { Icon } from './Icon'

export function StateConfirmation({work, status, busy, onConfirm, onClose, returnFocus}: {returnFocus: HTMLElement | null; work: WorkCard; status: CollectionStatus; busy: boolean; onConfirm: () => void; onClose: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null), id = useId()
  const title = status === 'completed' ? '看完这一轮了？' : work.collection.status === 'completed' ? '开始再次观看？' : work.collection.status === 'on_hold' || work.collection.status === 'dropped' ? '继续观看？' : '开始观看？'
  useEffect(() => {const previous = returnFocus ?? document.activeElement; dialog.current?.showModal(); return () => {if (previous instanceof HTMLElement && previous.isConnected) previous.focus()}}, [])
  return <dialog ref={dialog} className="resource-dialog quick-watch-dialog" aria-labelledby={id} onKeyDown={trapDialogFocus} onCancel={event => {event.preventDefault(); if (!busy) onClose()}}>
    <header className="quick-watch-heading"><div><p>{work.title}</p><h2 id={id}>{title}</h2></div><Button variant="ghost" size="icon" className="icon-button" aria-label="关闭状态确认" disabled={busy} onClick={onClose}><Icon name="close" size={19} /></Button></header>
    <p className="quick-watch-description">{status === 'completed' ? '标记为看过，并记下这一轮完成。无需逐集打勾。' : work.collection.status === 'completed' ? '标记为在看，开启下一轮。之前的历史与集状态保留。' : '标记为在看，接着记录这次观看。'}</p>
    <div className="dialog-actions"><Button variant="secondary" className="button secondary" disabled={busy} onClick={onClose}>取消</Button><Button variant="default" className="button primary" disabled={busy} onClick={onConfirm}>{busy ? '正在确认…' : status === 'completed' ? '确认看完' : '确认在看'}</Button></div>
  </dialog>
}
