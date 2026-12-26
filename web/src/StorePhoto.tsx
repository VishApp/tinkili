export function StorePhoto({ store }: { store: string }) {
  return <span className={'store-photo photo-' + store} aria-hidden="true" />
}
