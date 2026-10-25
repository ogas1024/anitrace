import { createContext, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'

const FeedbackContext = createContext<(message: string) => void>(() => {})
export const useCollectionFeedback = () => useContext(FeedbackContext)

export function CollectionFeedback({children}: {children: ReactNode}) {
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!message) return
    const timer = window.setTimeout(() => setMessage(''), 6000)
    return () => window.clearTimeout(timer)
  }, [message])
  return <FeedbackContext value={setMessage}>{children}<div className={`collection-toast ${message ? 'visible' : ''}`} role="status" aria-live="polite">{message}</div></FeedbackContext>
}
