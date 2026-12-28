import { groceries } from './groceries'
import { useEffect, useLayoutEffect, useRef, useState, type ChangeEvent } from 'react'
import { Art, Icon } from './Art'
import { message, readProductPhoto, request } from './api'
import { useWords } from './ui'
import './product-photo.css'

const maxBytes = 700 * 1024
const maxSide = 1280

type Props = {
  sku?: string
  photo?: string | null
  name: string
  hero?: boolean
  catalogue?: string
}
type Versions = { original: Blob; adjusted: Blob }

// Only the mounted editor can provide a preview before a photo is part of the catalogue.
const previews = new Map<string, Blob>()

function useBlobUrl(blob?: Blob) {
  const [preview, set] = useState<{ blob: Blob; url: string }>()
  useLayoutEffect(() => {
    if (!blob) {
      set(undefined)
      return
    }
    const url = URL.createObjectURL(blob)
    set({ blob, url })
    return () => URL.revokeObjectURL(url)
  }, [blob])
  return preview?.blob === blob ? preview?.url : undefined
}

export function catalogueIndex(id?: string, name?: string) {
  return groceries.findIndex(([sku, original]) => id === sku && name === original)
}
export function ProductPhoto({ photo, name, hero, catalogue, sku }: Props) {
  const [image, set] = useState<{ id: string; catalogue?: string; blob: Blob }>()
  const local = photo && !catalogue ? previews.get(photo) : undefined
  const url = useBlobUrl(
    local ?? (image?.id === photo && image?.catalogue === catalogue ? image?.blob : undefined),
  )
  useEffect(() => {
    set(undefined)
    if (!photo || local) return
    const controller = new AbortController()
    readProductPhoto(photo, controller.signal, catalogue)
      .then((blob) => {
        if (!controller.signal.aborted) set({ id: photo, catalogue, blob })
      })
      .catch(() => {})
    return () => controller.abort()
  }, [photo, catalogue, local])
  const index = catalogueIndex(sku, name)
  if (!photo && index >= 0)
    return (
      <svg
        className={'tk-art tk-grocery-photo' + (hero ? ' tk-photo-hero' : '')}
        aria-hidden="true"
        viewBox={[(index % 4) * 100, Math.floor(index / 4) * 100, 100, 100].join(' ')}
      >
        <image href="/pickup-groceries.webp" width="400" height="400" />
      </svg>
    )
  if (!url) return <Art item={name} hero={hero} />
  return (
    <img
      src={url}
      className={'tk-art tk-product-photo' + (hero ? ' tk-photo-hero' : '')}
      alt={name}
      decoding="async"
      onError={() => set(undefined)}
    />
  )
}

function canvasFor(source: CanvasImageSource, width: number, height: number, max = maxSide) {
  const factor = Math.min(1, max / Math.max(width, height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(width * factor))
  canvas.height = Math.max(1, Math.round(height * factor))
  const ctx = canvas.getContext('2d', { alpha: false, willReadFrequently: true })
  if (!ctx) throw new Error('This browser could not prepare a photo.')
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
  return ctx
}

async function jpeg(canvas: HTMLCanvasElement) {
  let source = canvas
  for (const limit of [maxSide, 1024, 800]) {
    if (Math.max(source.width, source.height) > limit)
      source = canvasFor(canvas, canvas.width, canvas.height, limit).canvas
    for (const quality of [0.91, 0.82, 0.72]) {
      const blob = await new Promise<Blob | null>((resolve) =>
        source.toBlob(resolve, 'image/jpeg', quality),
      )
      if (blob?.type === 'image/jpeg' && blob.size > 0 && blob.size <= maxBytes) return blob
    }
  }
  throw new Error('This photo could not fit within 700 KB. Choose a smaller image.')
}

async function versions(ctx: CanvasRenderingContext2D): Promise<Versions> {
  const canvas = ctx.canvas
  const original = await jpeg(canvas)
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height)
  const values = pixels.data
  // A monotone curve lifts midtones while preserving pure black and white label details.
  const remap = Uint8ClampedArray.from({ length: 256 }, (_, x) => x + 0.34 * x * (1 - x / 255))
  for (let i = 0; i < values.length; i += 4) {
    values[i] = remap[values[i]]
    values[i + 1] = remap[values[i + 1]]
    values[i + 2] = remap[values[i + 2]]
  }
  ctx.putImageData(pixels, 0, 0)
  const adjusted = await jpeg(canvas)
  return { original, adjusted }
}

async function prepare(file: File) {
  if (file.size > 24 * 1024 * 1024)
    throw new Error('This file is over 24 MB. Choose a smaller photo.')
  if (!file.size || !/^image\/(jpeg|png|webp|heic|heif|avif)$/i.test(file.type))
    throw new Error('Choose a product photo in JPEG, PNG, WebP, HEIC or AVIF format.')
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    try {
      await image.decode()
    } catch {
      throw new Error('This photo could not be read. Try a JPEG or take another photo.')
    }
    if (!image.naturalWidth || !image.naturalHeight) throw new Error('Choose another photo.')
    // Decoded browser images use the embedded orientation. Re-encoding drops the original metadata.
    return versions(canvasFor(image, image.naturalWidth, image.naturalHeight))
  } finally {
    URL.revokeObjectURL(url)
  }
}

function CameraIcon() {
  return (
    <svg
      width="19"
      height="19"
      viewBox="0 0 24 24"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinejoin="round"
      fill="none"
      aria-hidden="true"
    >
      <path d="M3 6.5h4L9 4h6l2 2.5h4a1 1 0 0 1 1 1V19a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7.5a1 1 0 0 1 1-1Z" />
      <circle cx="12" cy="13" r="4" />
    </svg>
  )
}

export function useProductPhoto({
  photo,
  name,
  disabled,
}: {
  photo?: string | null
  name: string
  disabled: boolean
}) {
  const { t } = useWords()
  const gallery = useRef<HTMLInputElement>(null)
  const nativeCamera = useRef<HTMLInputElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | undefined>(undefined)
  const sequence = useRef(0)
  const staged = useRef(new WeakMap<Blob, { id: string; until: number }>())
  const previewId = useRef('')
  const [active, camera] = useState(false)
  const [streaming, ready] = useState(false)
  const [working, preparePhoto] = useState(false)
  const [uploading, upload] = useState(false)
  const [error, warn] = useState('')
  const [pictures, replace] = useState<Versions | null>()
  const [enhanced, enhance] = useState(false)
  const selected = enhanced ? pictures?.adjusted : pictures?.original
  const originalUrl = useBlobUrl(pictures?.original)
  const adjustedUrl = useBlobUrl(pictures?.adjusted)
  const url = enhanced ? adjustedUrl : originalUrl
  const locked = working || active || uploading
  const exists = Boolean(pictures || (pictures === undefined && photo))
  useLayoutEffect(
    () => () => {
      previews.delete(previewId.current)
    },
    [selected],
  )
  const uploadLock = useRef(false)
  const errorText = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (error) errorText.current?.scrollIntoView({ block: 'nearest' })
  }, [error])
  function endCamera() {
    sequence.current++
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = undefined
    if (video.current) video.current.srcObject = null
    camera(false)
    ready(false)
  }
  useEffect(() => {
    function hide() {
      if (document.hidden && active) endCamera()
    }
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', hide)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      window.removeEventListener('pagehide', hide)
    }
  }, [active])
  useEffect(() => {
    if (active && disabled) endCamera()
  }, [active, disabled])
  useEffect(
    () => () => {
      sequence.current++
      stream.current?.getTracks().forEach((track) => track.stop())
    },
    [],
  )
  async function startCamera() {
    warn('')
    if (window.matchMedia('(pointer: coarse)').matches || !navigator.mediaDevices?.getUserMedia) {
      nativeCamera.current?.click()
      return
    }
    const token = ++sequence.current
    camera(true)
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1440 },
        },
      })
      if (sequence.current !== token) {
        media.getTracks().forEach((t) => t.stop())
        return
      }
      stream.current = media
      if (!video.current) throw new Error()
      video.current.srcObject = media
      media.getVideoTracks()[0].onended = () => {
        if (token === sequence.current) {
          endCamera()
          warn('Camera stopped. Try again or choose a file.')
        }
      }
      await video.current.play()
      if (sequence.current === token) ready(true)
    } catch (e) {
      if (token !== sequence.current) return
      endCamera()
      warn(
        e instanceof DOMException && e.name === 'NotAllowedError'
          ? 'Camera access is off. Allow the camera or choose a file.'
          : 'Camera unavailable. Choose a photo from this device.',
      )
    }
  }
  async function process(work: () => Promise<Versions>) {
    warn('')
    preparePhoto(true)
    try {
      const pair = await work()
      replace(pair)
      enhance(false)
    } catch (err) {
      warn(message(err))
    } finally {
      preparePhoto(false)
    }
  }
  function capture() {
    const el = video.current
    if (!streaming || !el?.videoWidth) return
    try {
      const ctx = canvasFor(el, el.videoWidth, el.videoHeight)
      endCamera()
      void process(() => versions(ctx))
    } catch {
      endCamera()
      warn('Could not take a photo. Try again or choose a file.')
    }
  }
  function pick(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) void process(() => prepare(file))
  }
  function remove() {
    replace(photo ? null : undefined)
    enhance(false)
    warn('')
  }
  async function stage(): Promise<{ photo?: string | null } | undefined> {
    if (locked || disabled || uploadLock.current) return
    if (!selected) return pictures === null ? { photo: null } : {}
    const saved = staged.current.get(selected)
    const token = sequence.current
    function remember(id: string, blob: Blob) {
      previews.delete(previewId.current)
      previewId.current = id
      previews.set(id, blob)
      return { photo: id }
    }
    if (saved && saved.until > Date.now()) return remember(saved.id, selected)
    uploadLock.current = true
    warn('')
    upload(true)
    try {
      const body = new FormData()
      body.append('photo', selected, 'product.jpg')
      const { id } = await request<{ id: string }>('photos', body)
      if (!id) throw new Error('Photo upload failed. Please try again.')
      if (token !== sequence.current) return
      staged.current.set(selected, { id, until: Date.now() + 55 * 60 * 1000 })
      return remember(id, selected)
    } catch (err) {
      warn(message(err))
      return
    } finally {
      uploadLock.current = false
      upload(false)
    }
  }
  const field = (
    <fieldset className="tk-photo-field" disabled={disabled || working || uploading}>
      <legend>
        {t('Product photo')} <span>{t('Optional')}</span>
      </legend>
      <input
        type="file"
        accept="image/*"
        ref={nativeCamera}
        capture="environment"
        aria-label={t('Camera photo')}
        hidden
        onChange={pick}
      />
      <input
        type="file"
        accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif"
        ref={gallery}
        aria-label={t('Choose product photo')}
        hidden
        onChange={pick}
      />
      {active ? (
        <div className="tk-camera-panel">
          <video autoPlay playsInline muted ref={video} aria-label={t('Camera preview')} />
          {!streaming && (
            <p className="small" role="status">
              {t('Waiting for the camera…')}
            </p>
          )}
          <div className="tk-photo-buttons">
            <button type="button" className="alt" onClick={endCamera}>
              {t('Cancel')}
            </button>
            <button type="button" className="action" onClick={capture} disabled={!streaming}>
              <CameraIcon />
              {t('Capture')}
            </button>
          </div>
        </div>
      ) : (
        <>
          {exists && (
            <div className="tk-photo-preview">
              {selected ? (
                <img src={url} alt={t('Product preview')} />
              ) : (
                <ProductPhoto photo={photo} name={name} />
              )}
            </div>
          )}
          {pictures && (
            <div className="tk-photo-compare" aria-label={t('Photo lighting')} role="group">
              <button type="button" aria-pressed={!enhanced} onClick={() => enhance(false)}>
                {t('Original')}
              </button>
              <button type="button" aria-pressed={enhanced} onClick={() => enhance(true)}>
                <Icon name="magic" size={15} />
                {t('Improve lighting')}
              </button>
            </div>
          )}
          <div className="tk-photo-buttons">
            <button type="button" onClick={startCamera}>
              <CameraIcon />
              {exists ? t('Retake') : t('Take photo')}
            </button>
            <button type="button" onClick={() => gallery.current?.click()}>
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
                aria-hidden="true"
              >
                <rect x="3" y="3" width="18" height="18" rx="3" />
                <circle cx="9" cy="9" r="1.6" />
                <path d="m3 17 5-4 4 3 5-5 4 4" />
              </svg>
              {exists ? t('Replace photo') : t('Choose file')}
            </button>
          </div>
          {working || uploading ? (
            <p className="small" role="status">
              {t(working ? 'Preparing photo on this device…' : 'Uploading photo for review…')}
            </p>
          ) : exists ? (
            <div className="tk-photo-foot">
              <span>{t(selected ? 'Check the label before review.' : 'Current photo')}</span>
              <button className="link" type="button" onClick={remove}>
                {t('Remove photo')}
              </button>
            </div>
          ) : (
            pictures === null && (
              <div className="tk-photo-foot">
                <span>{t('Photo will be removed.')}</span>
                <button type="button" className="link" onClick={() => replace(undefined)}>
                  {t('Restore')}
                </button>
              </div>
            )
          )}
        </>
      )}
      {error && (
        <p ref={errorText} className="error" role="alert">
          {t(error)}
        </p>
      )}
    </fieldset>
  )
  return { field, stage, locked, uploading }
}
