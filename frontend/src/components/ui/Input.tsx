import type { ComponentPropsWithRef } from 'react'
import { Input as Primitive } from '../primitives/input'
import { Textarea as TextareaPrimitive } from '../primitives/textarea'
import { cn } from '@/lib/utils'

export function Input({className, ...props}: ComponentPropsWithRef<'input'>) {
  return <Primitive variant={props.type === 'search' ? 'plain' : 'field'} {...props} className={cn('ui-input', className)} />
}
export function Textarea({className, ...props}: ComponentPropsWithRef<'textarea'>) {
  return <TextareaPrimitive {...props} className={cn('ui-input ui-textarea', className)} />
}
