import type { CollectionStatus } from '../../api/types'
import { collectionLabels } from '../libraryPresentation'
import type { IconName } from '../Icon'

const statusIcons: Record<CollectionStatus, IconName> = {
  wish: 'bookmark', watching: 'watching', completed: 'check', on_hold: 'pause', dropped: 'close',
}

export const collectionOptions = Object.entries(collectionLabels).map(([value, label]) => ({
  value, label, icon: statusIcons[value as CollectionStatus],
}))
