/**
 * The mark of the Betriebsagent: a B as a robot with a check mark. Drawn inline instead of as an
 * image, so "no images" stays a rule for everything that shows outside content.
 * The same drawing is in public/logo.svg for the browser tab.
 */
export function Logo({ className }: { className: string }) {
  return (
    <svg viewBox="0 0 384 384" className={className} aria-hidden="true">
      <g fill="currentColor">
        <path stroke="currentColor" strokeWidth="14" fill="none" d="M119 34L168 64 217 34M168 64V123" />
        <circle cx="119" cy="34" r="16" />
        <circle cx="217" cy="34" r="16" />
        <circle cx="168" cy="64" r="17" />
        <path
          fillRule="evenodd"
          d="M74 349V117Q74 100 91 100H217C257 100 286 129 283 186L177 282L155 261Q137 244 114 264Q97 281 114 298L158 340Q176 356 194 340L274 260C320 300 288 366 226 366H91Q74 366 74 349Z M134 140C86 140 86 212 134 212H221C269 212 269 140 221 140Z"
        />
        <rect x="139" y="158" width="20" height="36" rx="10" />
        <rect x="201" y="158" width="20" height="36" rx="10" />
      </g>
      <path
        className="fill-muted"
        d="M116 286Q108 277 122 267Q137 256 150 268L172 289Q177 294 182 289L280 201Q286 195 295 195H320Q329 195 322 203L189 333Q176 346 163 333Z"
      />
    </svg>
  )
}
