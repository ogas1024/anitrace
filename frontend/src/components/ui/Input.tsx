import type { ComponentPropsWithRef } from 'react'

export function Input({className = '', ...props}: ComponentPropsWithRef<'input'>) {
  return <input {...props} className={`ui-input ${className}`} />
}

export function Textarea({className = '', ...props}: ComponentPropsWithRef<'textarea'>) {
  return <textarea {...props} className={`ui-input ui-textarea ${className}`} />
}
