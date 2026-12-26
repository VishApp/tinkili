import { useWords } from './shared/ui'
import { Preferences } from './shared/Preferences'
import { Bird, Icon } from './shared/Art'

export type View = 'start' | 'customer' | 'shopkeeper' | 'orders'
export type SwitchView = (view: View) => void

export function Storefront({ name = 'Tinkili' }: { name?: string }) {
  const ink = '#26264f'
  const packetColors = ['#f58751', '#93d8bd', '#ffce65', '#c0b4ff', '#fec376']
  return (
    <svg className="store-scene" aria-hidden="true" viewBox="0 0 560 430" fill="none">
      <defs>
        <linearGradient id="store-sky" x2="0.2" y2="1">
          <stop stopColor="#dedcff" />
          <stop offset="1" stopColor="#eeebff" />
        </linearGradient>
        <linearGradient id="store-violet" x2=".1" y2="1">
          <stop stopColor="#7f74f8" />
          <stop offset="1" stopColor="#5143cf" />
        </linearGradient>
        <linearGradient id="store-copper" x2="0" y2="1">
          <stop stopColor="#ffcb7c" />
          <stop offset="1" stopColor="#f29854" />
        </linearGradient>
        <linearGradient id="store-mint" x2=".1" y2="1">
          <stop stopColor="#74cfab" />
          <stop offset="1" stopColor="#288e75" />
        </linearGradient>
        <linearGradient id="store-wall" x1="0" y1="0" x2="1" y2=".35">
          <stop stopColor="#f6d7a1" />
          <stop offset=".28" stopColor="#fff1ce" />
          <stop offset="1" stopColor="#ffecbf" />
        </linearGradient>
      </defs>
      <path
        fill="url(#store-sky)"
        d="M59 353C-2 241 107 68 245 43 400 14 552 146 517 309c-12 54-41 75-90 76H134q-55 0-75-32"
      />
      <g fill="#fff" opacity=".87">
        <path d="M30 164q0-14 15-14 9-33 38-16 16-3 20 14 18-2 23 16z" />
        <path d="M357 73q0-10 11-11 7-21 26-14 12-16 27 0 17 0 19 16 8 0 11 9z" />
      </g>
      <path
        d="M45 298v-53h17v-17h26v17h36v-56h28v180H45zm385 71V221h20v-37h22v38h27v54h19v93z"
        fill="#d3d0f5"
      />
      <ellipse cx="285" cy="385" rx="250" ry="17" fill="#d9d4f7" />
      <path d="M440 329c20-59 114-51 83 40h-91" fill="#8ecab8" />
      <g stroke="#304884" strokeWidth="4" strokeLinecap="round">
        <path d="M482 381V147" stroke="#5b5176" />
        <path d="M480 134q-14-21-29-15t-16 19" stroke="#5b5176" />
      </g>
      <path d="M482 133v42h-3v-42z" fill="#5b5176" />
      <path d="M435 125a13 13 0 0 0-13 13h26a13 13 0 0 0-13-13" fill="#48466b" />
      <path d="M428 138a7 7 0 0 0 14 0" fill="#ffbd57" />
      <path d="M97 126h369v243H97z" fill="#d99a79" />
      <path d="M106 127h344v249H106z" fill="url(#store-wall)" />
      <path d="M120 184h317v184H120z" fill="#7e4c48" />
      <path d="M129 183h299v173H129z" fill="#583c54" />
      {[0, 1, 2].map((row) => (
        <g key={row} transform={'translate(130 ' + (211 + 40 * row) + ')'}>
          {Array.from({ length: 14 }, (_, i) => (
            <g key={i} transform={'translate(' + i * 21 + ' 0)'}>
              <rect
                x="2"
                y={i % 2 ? 0 : 4}
                width="17"
                height={i % 2 ? 25 : 21}
                rx={row === 1 ? 5 : 2}
                fill={packetColors[(i + row * 2) % 5]}
              />
              <path d="M3 12h15v7H3z" fill="#fff3da" />
              <path d="M6 15h8" stroke="#be8c69" strokeWidth="1.6" />
              {row === 1 && (
                <rect x="4" y={i % 2 ? -2 : 2} width="13" height="5" rx="1.5" fill="#e45e4f" />
              )}
            </g>
          ))}
          <path d="M-3 25h301v6H-3" fill="#db955f" />
          <path d="M-3 31h301v3H-3" fill="#392b44" />
        </g>
      ))}
      <path fill="#ffdc91" d="M194 188h9v143h-9zm147 0h9v143h-9z" />
      <path
        d="M104 182h349v30q-9 10-28-3-14 18-36 0-11 16-37 0-19 16-38 0-13 15-37 0-13 15-38 0-12 16-37 0-17 17-38 0-19 18-36 0-13 10-24 5"
        fill="#252141"
        opacity=".24"
      />
      <path d="M104 75h347q9 0 9 9v61H95V84q0-9 9-9" fill="#c9a876" />
      <rect x="92" y="69" width="365" height="70" rx="10" fill="#fff5dd" />
      <rect
        x="100"
        y="77"
        width="349"
        height="54"
        rx="6"
        fill="#ffefc8"
        stroke="#e5bf88"
        strokeWidth="1.5"
      />
      <text
        x="275"
        y="114"
        textAnchor="middle"
        fill="#33285f"
        fontFamily="system-ui,sans-serif"
        fontWeight="830"
        letterSpacing="-1.4"
        fontSize="33"
      >
        {name}
      </text>
      {[131, 421].map((x) => (
        <path
          key={x}
          transform={'translate(' + x + ' 103)'}
          d="M0-9Q1 0 9 0 1 1 0 9-1 1-9 0-1-1 0-9"
          fill="#f2a143"
        />
      ))}
      {Array.from({ length: 11 }, (_, i) => {
        const start = 93 + i * 33,
          base = 71 + i * 37
        return (
          <g key={i}>
            <path
              d={'M' + start + ' 136h33l' + (base + 37 - start - 33) + ' 45h-37Z'}
              fill={i % 2 ? '#fff8e9' : 'url(#store-violet)'}
            />
            <path
              d={'M' + base + ' 180h37v5a18.5 17 0 0 1-37 0Z'}
              fill={i % 2 ? '#f3dcb7' : '#4639b7'}
            />
          </g>
        )
      })}
      <path stroke="#4a3687" strokeWidth="5" strokeLinecap="round" d="M94 136h361" />
      <g transform="translate(271 239)">
        <path d="M-48 88v-15C-48 38-27 29 1 29s51 12 51 45v14" fill="#ffb76f" />
        <path d="M-26 34v56h55V35l-11-4v22h-33V31" fill="#4753ac" />
        <path d="M-14 16h27v20q-12 17-27-1" fill="#b96142" />
        <ellipse cy="-1" rx="33" ry="28" fill={ink} />
        <path d="M-26-9q11 2 16-11c7 6 19 11 36 9v17a26 26 0 0 1-52 0" fill="#d9855a" />
        <g fill="#d9855a">
          <circle cx="-26" cy="2" r="6" />
          <circle cx="26" cy="2" r="6" />
        </g>
        <g stroke={ink} strokeWidth="2.2" strokeLinecap="round">
          <path d="M-16-5l7-1M8-6l7 1M-12 1v2M12 1v2" />
          <path d="M-7 16q7 6 14 0" />
        </g>
        <path fill={ink} d="M0 8q10-1 14 6Q6 16 0 12q-7 5-14 2Q-9 7 0 8Z" />
        <path stroke="#a94f3c" strokeLinecap="round" strokeWidth="1.6" d="m0 2-2 5h4" />
        <path d="M-45 64q4-9 11-7l28 11q10 4 6 17l-41-8q-9-4-4-13" fill="#d9855a" />
      </g>
      <rect x="116" y="319" width="322" height="55" rx="3" fill="#d47748" />
      <path d="M120 326h314v42H120z" fill="#f29b5b" />
      {Array.from({ length: 15 }, (_, i) => (
        <path key={i} d={'M' + (126 + i * 21) + ' 328v37'} stroke="#dc8253" strokeWidth="2" />
      ))}
      <rect x="109" y="313" width="337" height="11" rx="4" fill="#ffda98" />
      <path d="M94 373h370v11H94z" fill="#a87d75" />
      <path d="M90 369h375v9H90z" fill="#eab989" />
      <g transform="translate(319 280)">
        <path d="M5 33 0 2q3-5 8-4l36 2 4 33" fill="#4b4883" />
        <path d="M6 4h31l3 20H9z" fill="#92e6de" />
        <path d="M-3 28h57v6H-3" fill="#343761" />
        <path d="M20 10h11m-13 5h15" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      </g>
      {[0, 1].map((j) => (
        <g
          key={j}
          transform={'translate(' + (j === 0 ? 81 : 352) + ' ' + (j === 0 ? 329 : 324) + ')'}
        >
          <path d="M0 8h108v45H0z" fill="#aa603e" />
          {[0, 1].map((row) => (
            <g key={row} transform={'translate(' + (row ? 6 : 14) + ' ' + (row ? 10 : -3) + ')'}>
              {Array.from({ length: row ? 6 : 5 }, (_, i) => (
                <g key={i} transform={'translate(' + i * 16 + ' ' + (i % 2 ? 0 : -4) + ')'}>
                  <circle
                    cx="7"
                    cy="2"
                    r="11"
                    fill={j === 0 ? (i % 2 ? '#ffb72a' : '#fd912c') : i % 2 ? '#eb5c4e' : '#ff8065'}
                  />
                  <path d="M7-8q-7-1-8-6 8-2 8 6" fill="#3e9264" />
                  <path
                    d="M1-1q0-4 4-5"
                    stroke="#ffecb0"
                    opacity=".7"
                    strokeWidth="2"
                    strokeLinecap="round"
                  />
                </g>
              ))}
            </g>
          ))}
          <rect x="-3" y="12" width="114" height="17" rx="2" fill="url(#store-copper)" />
          <rect x="-3" y="32" width="114" height="17" rx="2" fill="url(#store-copper)" />
          <path d="M5 9h8v44H5zm90 0h8v44h-8z" fill="#c9804e" />
        </g>
      ))}
      <g transform="translate(46 323)">
        <path
          d="M7 23C-27-10-8-26 10 4c-14-47 8-62 16-10 16-45 35-19 7 14 35-25 38-6 4 17"
          fill="url(#store-mint)"
        />
        <path d="M1 20h42l-5 40H8Z" fill="#8554bd" />
        <rect x="-3" y="17" width="49" height="10" rx="3" fill="#a88be8" />
      </g>
      <g transform="translate(476 318)">
        <path
          d="M-8 6c-30-61 11-50 14-2C1-68 39-59 19 3 60-42 55-6 25 16"
          fill="url(#store-mint)"
        />
        <path d="M-10 10h38l-5 54H-4Z" fill="#e28b64" />
        <rect x="-15" y="7" width="49" height="12" rx="4" fill="#ffbc8d" />
      </g>
      <path d="M195 386h149l8 9H188Z" fill="#8575e8" />
      <path d="M206 390h126" stroke="#d3caff" strokeWidth="2" strokeDasharray="8 3" />
      <g transform="translate(156 27) rotate(-8)">
        <path
          d="M1 9q5 3 15 3c8-14 28-9 24 9C37 39 22 42 9 33l-10 3 5-10Z"
          fill="url(#store-violet)"
        />
        <path d="M3 14q12 0 28 13Q12 40 3 14Z" fill="#9dd8ff" />
        <path d="M39 12 49 19 39 22Z" fill="#fc9947" />
        <circle cx="32" cy="14" r="4" fill="white" />
        <circle cx="33" cy="14" r="2" fill={ink} />
        <path d="M16 7q0-3-5-4m9 2-1-4" stroke="#695bc5" strokeWidth="2" strokeLinecap="round" />
      </g>
      <g fill="#8874df">
        <path d="M85 41q1 12 12 12-11 1-12 12-1-11-12-12 11-1 12-12M492 82q1 11 10 11-9 1-10 11-1-10-10-11 9-1 10-11" />
      </g>
    </svg>
  )
}

export function Brand({ onHome, busy }: { onHome?: () => void; busy?: boolean }) {
  const mark = (
    <>
      <Bird />
      Tinkili
    </>
  )
  return onHome ? (
    <button className="market-brand" aria-label="Tinkili home" disabled={busy} onClick={onHome}>
      {mark}
    </button>
  ) : (
    <span className="market-brand">{mark}</span>
  )
}
export function Landing({ go }: { go: SwitchView }) {
  const { t, english } = useWords()
  return (
    <main className="landing">
      <div className="landing-wrap">
        <header className="landing-top">
          <Brand />
          <Preferences />
        </header>
        <div className="introduction">
          <div className="front-art">
            <Storefront />
          </div>
          <section className="intro-copy">
            <h1>
              {english ? 'Order groceries.' : t('Shop groceries')}
              <br />
              <em>{english ? 'Run the shop.' : t('Open counter')}</em>
            </h1>
            <p>
              {english
                ? 'Speak or type to order for pickup, check stock or record a sale.'
                : t('How can I help?')}
            </p>
            <div className="role-cards">
              <button
                className="customer-card"
                aria-label={t('Shop groceries')}
                onClick={() => go('customer')}
              >
                <span className="role-symbol">
                  <Icon name="basket" size={26} />
                </span>
                <span>
                  {t('Shop groceries')}
                  <small>{t('Order for pickup')}</small>
                </span>
                <Icon name="arr" size={22} />
              </button>
              <button
                className="keeper-card"
                aria-label={t('Open counter')}
                onClick={() => go('shopkeeper')}
              >
                <span className="role-symbol">
                  <Icon name="store" size={26} />
                </span>
                <span>
                  {t('Open counter')}
                  <small>{t('Manage sales, stock and orders')}</small>
                </span>
                <Icon name="arr" size={22} />
              </button>
            </div>
          </section>
        </div>
      </div>
    </main>
  )
}
