import { Icon } from '../shared/Art'

export function StorePhoto({ store }: { store: string }) {
  if (store === 'owner')
    return <span className="store-photo photo-owner" aria-hidden="true"><Icon name="store" size={32} /></span>
  return <span className={'store-photo photo-' + store} aria-hidden="true" />
}
