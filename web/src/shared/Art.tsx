const paths = {
  home: <path d="M3 10 12 2.8 21 10v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z" />,
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="7.2" />
      <path d="m16 16 5 5" />
    </>
  ),
  heart: <path d="M12 21 3.7 12.4C-1 7 5.8-.7 12 5.6 18.2-.7 25 7 20.3 12.4Z" />,
  list: <path d="M4 6h.1M4 12h.1M4 18h.1M9 6h11M9 12h11M9 18h11" />,
  tag: <path d="M3 3h9l9 9-9 9-9-9ZM8 8h.1" />,
  mic: (
    <>
      <rect x="8" y="2" width="8" height="13" rx="4" />
      <path d="M4.5 10.5v1a7.5 7.5 0 0 0 15 0v-1M12 19v3M9 22h6" />
    </>
  ),
  audio: <path d="M3 9h4l5-4v14l-5-4H3zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12" />,
  muted: <path d="M3 9h4l5-4v14l-5-4H3zM16 10l5 5m0-5-5 5" />,
  keyboard: (
    <>
      <rect x="2" y="5" width="20" height="14" rx="3" />
      <path d="M6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M8 15.3h8" />
    </>
  ),
  store: (
    <>
      <path d="M4 10v10a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V10M5 3h14l3 6a3.35 3.35 0 0 1-6.67 0 3.33 3.33 0 0 1-6.66 0A3.35 3.35 0 0 1 2 9zM9 21v-6h6v6M9 9l1-6m5 6-1-6" />
    </>
  ),
  box: (
    <>
      <path d="m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5v4" />
    </>
  ),
  book: (
    <>
      <path d="M5 3h13a2 2 0 0 1 2 2v16H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM7 3v18M11 7h5m-5 3h5m-4.5-3a3 3 0 0 1 0 6H11l4 4" />
    </>
  ),
  chart: (
    <>
      <path d="M3 20h18M6 16V9m6 7V4m6 12v-5" strokeWidth="2.45" />
    </>
  ),
  globe: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <ellipse cx="12" cy="12" rx="4.2" ry="9.5" />
      <path d="M2.5 12h19" />
    </>
  ),
  down: (
    <>
      <path d="m6 9 6 6 6-6" />
    </>
  ),
  go: (
    <>
      <path d="m9 6 6 6-6 6" />
    </>
  ),
  back: (
    <>
      <path d="M20 12H4m7-7-7 7 7 7" />
    </>
  ),
  send: (
    <>
      <path d="M12 20V4m-7 7 7-7 7 7" />
    </>
  ),
  add: (
    <>
      <path d="M5 12h14M12 5v14" />
    </>
  ),
  minus: (
    <>
      <path d="M5 12h14" />
    </>
  ),
  cal: (
    <>
      <rect x="3" y="5" width="18" height="16" rx="3" />
      <path d="M7 3v4m10-4v4M3 10h18m-9 3v2m0 3h.01" />
    </>
  ),
  tick: (
    <>
      <path d="m4 12 5.2 5.3L20 6.7" />
    </>
  ),
  x: (
    <>
      <path d="m6 6 12 12M6 18 18 6" />
    </>
  ),
  basket: (
    <>
      <path d="M2 9h20l-3 11H5L2 9ZM6 9l4-6m8 6-4-6M9 13v3m6-3v3" />
    </>
  ),
  receipt: (
    <>
      <path d="M5 3l2 1 2.5-1L12 4l2.5-1L17 4l2-1v18l-2-1-2.5 1-2.5-1-2.5 1L7 20l-2 1zM9 9h6m-6 4h6" />
    </>
  ),
  ask: (
    <>
      <path d="M21 12a9 9 0 0 1-9 9 10 10 0 0 1-4-.9L3 21l.9-5A9 9 0 1 1 21 12ZM8 10h8m-8 4h5" />
    </>
  ),
  user: (
    <>
      <circle cx="12" cy="7" r="4" />
      <path d="M4 21v-2a8 6 0 0 1 16 0v2" />
    </>
  ),
  eye: (
    <>
      <path d="M2 12Q12-3 22 12 12 27 2 12Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  closed: (
    <>
      <path d="m3 3 18 18M9 5.5Q16 4 22 12l-2 2.5M5 8l-3 4q6 9 15 6M10 10a3 3 0 0 0 4 4" />
    </>
  ),
  stop: (
    <>
      <rect x="5" y="5" width="14" height="14" rx="3" fill="currentColor" stroke="none" />
    </>
  ),
  history: (
    <>
      <path d="M3 12a9 9 0 1 1 3 6.7M3 5v7h6m3-5v5l3.5 2" />
    </>
  ),
  magic: (
    <>
      <path
        d="M9.5 3c1 6.3 2.6 8 8.5 9-5.9 1-7.5 2.7-8.5 9C8.5 14.7 7 13 1.5 12 7 11 8.5 9.3 9.5 3Z"
        fill="currentColor"
        stroke="none"
      />
      <path d="M18 2v6m-3-3h6m-2 11v4m-2-2h4" strokeWidth="1.75" />
    </>
  ),
  arr: (
    <>
      <path d="M4 12h16m-6-6 6 6-6 6" />
    </>
  ),
  undo: (
    <>
      <path d="m8 4-5 5 5 5M3 9h10a7 7 0 0 1 0 14" transform="translate(0 -1)" />
    </>
  ),
  pen: (
    <>
      <path d="m15 5 4 4M4 16 17 3a2 2 0 0 1 3 0l1 1a2 2 0 0 1 0 3L8 20l-5 1z" />
    </>
  ),
}
export type SymbolName = keyof typeof paths
export function Icon({
  name,
  size = 21,
  weight = 1.85,
}: {
  name: SymbolName
  size?: number
  weight?: number
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth={weight}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  )
}
export function Bird() {
  return (
    <svg width="37" height="37" viewBox="0 0 44 44" aria-hidden="true">
      <defs>
        <linearGradient id="bird" x1=".24" y1=".05" x2=".66" y2="1">
          <stop stopColor="var(--bird-top)" />
          <stop offset=".95" stopColor="var(--bird-base)" />
        </linearGradient>
      </defs>
      <path
        d="M4 12c5 3 9 4 14 2C23 2 36 6 36 18v4C35 37 19 41 9 32l-6 3 3-9C5 22 4 17 4 12"
        fill="url(#bird)"
      />
      <path d="M5 16c12-3 14 11 25 7-5 13-22 10-25-7" fill="var(--bird-wing)" />
      <path
        d="M6 16c10 0 13 12 23 8"
        stroke="var(--a-paper)"
        strokeWidth="1.1"
        opacity=".86"
        fill="none"
      />
      <circle cx="28.3" cy="15.5" r="4" fill="#fff" />
      <circle cx="29.3" cy="15.3" r="2.15" fill="var(--bird-eye)" />
      <path d="M35 16.5 43 20l-8 4z" fill="var(--bird-tip)" />
      <path
        d="M16 9q-2-4-6-5m10 3-2-5"
        stroke="var(--bird-base)"
        strokeWidth="2.9"
        strokeLinecap="round"
      />
    </svg>
  )
}
const goods = {
  rice: (
    <>
      <path fill="#d8ac66" d="M21 7q12 7 23 1l-5 12C58 36 56 53 46 56H18C3 52 11 29 24 20Z" />
      <path fill="#f7d79f" d="M24 19 21 7l11 5 9-3-6 11q13 9 11 26c-1 8-12 9-24 9C5 54 10 30 24 19Z" />
      <path d="M22 19q9 3 18 0" stroke="#b56c34" strokeWidth="4" strokeLinecap="round" />
      <path d="M23 25q-8 3-8 16" fill="none" stroke="#ffeabf" strokeWidth="3" strokeLinecap="round" />
      <ellipse cx="30" cy="38" rx="12" ry="10" fill="#fff9ea" />
      <path
        d="M27 44q7-5 7-14m-5 11q-6-1-6-6 5 0 6 6m3-5q-4 0-4-5 4 1 4 5m-2 5q2-5 7-5-1 5-7 5"
        fill="#85a267"
        stroke="#68834d"
        strokeWidth="1.4"
        strokeLinecap="round"
      />
    </>
  ),
  tea: (
    <>
      <path fill="#25584a" d="m10 15 28-6 16 9v32l-27 7-17-10Z" />
      <path fill="#4a9a77" d="m10 15 16 10 28-7-16-9Z" />
      <path fill="#2d805e" d="M26 25v32l28-7V18Z" />
      <path fill="#f1c577" d="m10 15 16 10 28-7v6l-28 7-16-10Zm0 28 16 9 28-7v4l-28 7-16-9Z" />
      <path fill="#fff5cc" d="M32 36l13-3q1 8-6 11-7 1-7-8Z" />
      <path stroke="#fff5cc" fill="none" strokeWidth="1.7" d="M44 34q8-4 3 3l-3 1" />
      <path fill="#abe28d" d="M39 32q-5 0-5-4 6-1 5 4m1 0q0-5 6-6-2 5-6 6" />
    </>
  ),
  biscuit: (
    <>
      <path fill="#a53748" d="m5 23 45-8 10 24-43 11Z" />
      <path fill="#f46552" d="m7 20 44-6 7 19-42 11Z" />
      <path fill="#ffc668" d="m11 20 34-5 6 20-29 8Z" />
      <circle cx="36" cy="30" r="12" fill="#b06733" />
      <circle cx="34" cy="28" r="12" fill="#f1bc69" stroke="#e89d44" strokeWidth="2" />
      <path
        d="M29 24h.1m7-2h.1m-4 7h.1m8-1h.1m-11 5h.1m8 1h.1"
        stroke="#9d512c"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  ),
  milk: (
    <>
      <path fill="#d1e5f7" d="m18 15 13-6 15 12v33l-11 5-18-6z" />
      <path d="M18 20 24 9l14 3 8 9-11 4z" fill="#f2f7fc" />
      <path d="m24 8 14 3v4l-14-3z" fill="#2867bf" />
      <path d="m38 14 8 7-11 4z" fill="#9ccbeb" />
      <path d="M17 20l18 4v35l-18-5z" fill="#f9fcff" />
      <path d="m17 20 18 4v9l-18-5zM17 44q7-4 18 3v12l-18-5z" fill="#4c9ada" />
      <path d="m35 24 11-3v33l-11 5z" fill="#2774bf" />
      <path d="M27 30c-1 4-5 6-5 9a4.5 4.5 0 0 0 9 0c0-3-3-6-4-9" fill="#358bd4" />
      <path
        d="m20 49 11 3m7-24 5-1m-5 4 5-1m-5 5 4-1"
        stroke="#fff"
        strokeLinecap="round"
        opacity=".82"
        strokeWidth="1.6"
      />
    </>
  ),
  bread: (
    <>
      <path d="m13 21-3-8 6 3 5-7 3 9 7-3-5 9Z" fill="#f1c083" />
      <path d="M11 25 8 38q-4 9 1 13l25 8 21-9V29l-18-8-13-2z" fill="#ecd0a4" />
      <path d="m9 39 1-9q1-8 13-9 9-2 17 1l9 5 5 11-15 17-28-6z" fill="#c27530" />
      <path d="m16 25 15-5c8-2 17 2 21 8l-16 9-3 14-19-8z" fill="#e9a649" />
      <path d="M9 46V35c-7-12 17-18 23-5 3 4 1 7 0 8l1 14z" fill="#ba6a2c" />
      <path d="M12 45V34c-6-10 15-14 18-2 1 3 0 4-1 5l1 12z" fill="#ffe8b1" />
      <path d="M32 38c-2-6 4-13 15-13q11 0 9 10l-1 15-22 8z" fill="#eb9b3c" />
      <path d="M37 39c-3-6 3-11 10-11 6 0 8 5 5 10v10l-15 6z" fill="#ffedbd" />
      <path d="m9 39 23 6 1 13-24-7z" fill="#c64437" />
      <path
        d="m14 44 13 3m-9 2 6 1M14 20l9 2"
        stroke="#fff6d4"
        strokeWidth="2.3"
        strokeLinecap="round"
      />
      <path d="m14 20 9 2" stroke="#cf4d32" strokeWidth="3.4" strokeLinecap="round" />
    </>
  ),
  eggs: (
    <>
      <path fill="#94b4a4" d="m5 34 21-10 33 10-3 13-16 10-30-7z" />
      <g fill="#dfaa73">
        <ellipse cx="25" cy="28" rx="8" ry="12" />
        <ellipse cx="40" cy="28" rx="8" ry="13" />
        <ellipse cx="50" cy="32" rx="8" ry="12" />
      </g>
      <g fill="#f2ca94">
        <ellipse cx="15" cy="33" rx="8.5" ry="12" />
        <ellipse cx="30" cy="36" rx="9" ry="13" />
        <ellipse cx="44" cy="38" rx="8" ry="12" />
      </g>
      <path d="M5 34q6 7 14 3 7 7 15 4 6 6 13 1l12-8-3 14-15 10-32-7z" fill="#90b4a1" />
      <path d="m5 34 33 10 3 14-10-2-3-9-3 7-8-2-3-8-1 7-5-1z" fill="#b8d4be" />
      <path d="m39 45 2 13 15-10 3-14-5 4-3 9-2-6-4 2-2 8-1-7z" fill="#65917e" />
      <path
        d="M12 28q1-3 3-3m12 6q1-4 3-4m11 7q1-3 3-3m-7-9 2-2"
        fill="none"
        stroke="#fff0cf"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  soap: (
    <>
      <path d="m5 29 19-15 34 9 1 19-20 14-33-9z" fill="#de888e" />
      <path d="m5 29 19-15 34 9-20 15z" fill="#ffd6d7" />
      <path d="m5 29 33 9 1 18-33-9z" fill="#ec9da6" />
      <path d="m38 38 20-15 1 19-20 14z" fill="#c96f81" />
      <path d="m10 30 18-15 16 4-18 16 1 18-16-5z" fill="#fff3df" />
      <path d="M23 26c-4-4 2-8 5-5 3-4 9 0 6 3 6 3 0 8-3 5-2 4-8 2-6-1q-6 1-2-2" fill="#ed7687" />
      <circle cx="28" cy="25" r="2" fill="#ffd582" />
      <path d="m14 38 8 2m-7 3 6 1m22-2 11-8" stroke="#a75969" strokeLinecap="round" strokeWidth="2" />
    </>
  ),
  oil: (
    <>
      <path d="M25 14h14v9l6 7v24q-13 7-26 0V30l6-7z" fill="#f5c14a" />
      <rect x="24" y="8" width="16" height="8" rx="2" fill="#298365" />
      <path d="M21 34h22v15H21z" fill="#fff2c2" />
      <circle cx="33" cy="41" r="6" fill="#96592f" />
      <circle cx="32" cy="40" r="4.5" fill="#fffceb" />
      <path
        d="M24 29v-1l4-5v-4"
        stroke="#fff"
        strokeWidth="3"
        strokeLinecap="round"
        opacity=".7"
        fill="none"
      />
    </>
  ),
  other: (
    <>
      <path d="m9 21 22-11 23 11v26L31 58 9 47z" fill="#d79f64" />
      <path d="m9 21 22 11 23-11-23-11z" fill="#f4ce95" />
      <path d="M31 32v26l23-11V21z" fill="#be7f46" />
      <path d="m17 17 23 11v9l6-3v-9L23 14z" fill="#ffeac0" />
    </>
  ),
}
export function Art({ item, hero }: { item: string; hero?: boolean }) {
  const found = Object.keys(goods).find((key) => item.toLowerCase().includes(key)) as
    | keyof typeof goods
    | undefined
  if (hero && found === 'milk')
    return (
      <svg viewBox="0 0 122 142" aria-hidden="true">
        <defs>
          <linearGradient id="tas-milk-side" x1="0" y1="0" x2=".8" y2="1">
            <stop stopColor="#b4d9ff" />
            <stop offset="1" stopColor="#79a2fd" />
          </linearGradient>
          <linearGradient id="tas-milk-face" x1=".1" y1="0" x2=".8" y2="1">
            <stop stopColor="#fcfdff" />
            <stop offset="1" stopColor="#d9e4ff" />
          </linearGradient>
          <linearGradient id="tas-blue" x2=".8" y2="1">
            <stop stopColor="#8397ff" />
            <stop offset="1" stopColor="#3648cb" />
          </linearGradient>
        </defs>
        <ellipse cx="62" cy="125" rx="47" ry="8" fill="#7080be" opacity=".13" />
        <g transform="rotate(8 64 70)">
          <path d="m27 43 14-22 41-5 16 16-11 82-11 13-48-11Z" fill="#5475ee" />
          <path d="M28 43 42 21l36 6-8 25Z" fill="#ecf4ff" />
          <path d="m78 27 6-5 16 15-30 15z" fill="url(#tas-milk-side)" />
          <path d="m78 27 6-5 4 12-18 18z" fill="#6484e5" />
          <path d="M41 12 84 17v7l-6 4-37-6z" fill="#5066e4" />
          <path d="m41 12 37 5v11l-37-6z" fill="#899dff" />
          <path
            d="m29 42 42 10v75l-43-11z"
            fill="url(#tas-milk-face)"
            stroke="#a5b8ee"
            strokeWidth=".8"
          />
          <path d="M71 52 100 37v73l-29 17z" fill="url(#tas-milk-side)" />
          <path d="M28 66q11-11 23-4t20 4v28q-16 6-26-2t-17-4z" fill="url(#tas-blue)" />
          <path d="m71 66 29-17v28L71 94z" fill="#3b58ce" />
          <path d="M50 68c-1 4-8 8-8 14 1 9 15 10 16 1 0-6-6-10-8-15z" fill="#fff" />
          <path
            d="M80 90l13-7m-13 12 13-7m-13 12 8-5"
            stroke="#fff"
            strokeLinecap="round"
            strokeWidth="2"
            opacity=".9"
          />
          <path d="m33 107 21 6m-21-11 10 3" stroke="#8ea4f2" strokeWidth="2.8" strokeLinecap="round" />
          <ellipse cx="49" cy="33" rx="9" ry="6" fill="#788deb" />
          <ellipse cx="49" cy="30" rx="9" ry="5" fill="#bbcaff" />
        </g>
        <circle cx="89" cy="101" r="23" fill="#e09b31" />
        <circle cx="89" cy="99" r="22" fill="#ffcb66" />
        <circle cx="89" cy="99" r="17" fill="#fff5da" />
        <path d="M89 88v12l8 4" fill="none" stroke="#a05c1c" strokeWidth="3" strokeLinecap="round" />
        <path
          d="M30 22v12m-6-6h12m60-19v9m-4.5-4.5h9M10 73v8m-4-4h8"
          stroke="#7785e5"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
      </svg>
    )
  return (
    <svg aria-hidden="true" className="tk-art" viewBox="0 0 64 64">
      <ellipse cx="32" cy="55" rx="24" ry="4" fill="light-dark(#513f2820,#00000035)" />
      {goods[found || 'other']}
    </svg>
  )
}
export const silk = (
  <svg className="aurora" viewBox="0 0 398 140" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id="tas-silk">
        <stop stopColor="#62c7ff" stopOpacity=".3" />
        <stop offset=".16" stopColor="#4996ff" />
        <stop offset=".36" stopColor="#7554fc" />
        <stop offset=".58" stopColor="#565bff" />
        <stop offset=".8" stopColor="#9550ee" />
        <stop offset="1" stopColor="#fc76bb" stopOpacity=".72" />
      </linearGradient>
    </defs>
    <g fill="none" stroke="url(#tas-silk)">
      {Array.from({ length: 44 }, (_, i) => {
        const t = i / 43
        const d =
          'M-14 ' +
          (78 - 62 * t) +
          ' C 49 ' +
          (8 + 90 * t) +
          ' 71 ' +
          (139 - 88 * t) +
          ' 122 ' +
          (74 - 17 * t) +
          ' S 207 ' +
          (32 + 54 * t) +
          ' 256 ' +
          (75 + 9 * t) +
          ' C 304 ' +
          (125 - 99 * t) +
          ' 329 ' +
          (-18 + 93 * t) +
          ' 412 ' +
          (68 + 53 * t)
        return <path key={'p' + i} d={d} opacity={0.17 + 0.37 * (1 - t)} strokeWidth={0.6 + t * 0.31} />
      })}
      {Array.from({ length: 21 }, (_, j) => (
        <path
          key={'e' + j}
          d={`M-8 ${89 + j * 0.9} Q47 ${27 - j * 1.1} 98 ${64 + j * 1.6} T226 68 Q302 ${139 - j * 2.6} 408 ${25 + j * 1.5}`}
          opacity={0.15 + j * 0.006}
          strokeWidth={0.8}
        />
      ))}
    </g>
  </svg>
)
