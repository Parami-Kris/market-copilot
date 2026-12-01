// Same artwork as public/market-copilot-icon.svg: a speech bubble (voice) holding three
// rising bars (markets). Keep the two in sync.
export default function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg className="brand__mark" viewBox="0 0 64 64" width={size} height={size} aria-hidden="true">
      <defs>
        <linearGradient id="mc-logo-g" x1="0.1" y1="0.95" x2="0.95" y2="0.05">
          <stop offset="0" stopColor="#2fd3b9" />
          <stop offset="0.55" stopColor="#6f86ff" />
          <stop offset="1" stopColor="#9b6bff" />
        </linearGradient>
      </defs>
      <path
        fill="url(#mc-logo-g)"
        d="M32 4C47.5 4 60 15.6 60 30S47.5 56 32 56c-4.1 0-8-.8-11.5-2.3L7 59l3.9-12.2C6.9 42.3 4 36.4 4 30 4 15.6 16.5 4 32 4z"
      />
      <rect x="17" y="31" width="7" height="12" rx="3.5" fill="#fff" opacity="0.75" />
      <rect x="28.5" y="24" width="7" height="19" rx="3.5" fill="#fff" opacity="0.88" />
      <rect x="40" y="16" width="7" height="27" rx="3.5" fill="#fff" />
    </svg>
  );
}
