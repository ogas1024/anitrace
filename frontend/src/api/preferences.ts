import { useQuery } from '@tanstack/react-query'
import { requestJson } from './client'
import { isDemoMode } from './mode'
import { readScoresPreference } from '../components/libraryPresentation'

export interface Preferences {show_ratings: boolean}
export const preferencesQuery = {queryKey: ['preferences'], queryFn: ({signal}: {signal: AbortSignal}) => requestJson<Preferences>('/preferences', {signal}), retry: false}
export function useScores() {
  const query = useQuery({...preferencesQuery, enabled: !isDemoMode})
  return isDemoMode ? readScoresPreference() : (query.data?.show_ratings ?? false)
}
