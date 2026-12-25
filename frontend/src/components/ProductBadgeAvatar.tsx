import React from 'react';

export interface ProductBadgeAvatarProps {
  title: string;
  isOwn?: boolean;
  rank?: number | null;
  size?: 'sm' | 'md';
}

const GENERIC_PRODUCT_WORDS = new Set([
  'baby',
  'bottle',
  'washer',
  'sterilizer',
  'dryer',
  'steam',
  'electric',
  'pro',
  'plus',
  'mini',
  'max',
  'smart',
  'portable',
  'compact',
  'all',
  'in',
  'one',
  'with',
  'and',
  'for',
  'the',
  'advanced',
  'deluxe',
  'machine',
  'cleaner',
  'sanitizer',
  'kit',
  'set',
  'new',
  'ultra',
  'lite',
  'auto',
  'automatic',
  'uv',
  'hepa',
  'filter',
  'countertop',
  'sanitizing',
  'cleaning',
  'drying',
]);

function deriveBrandMonogram(title: string): string {
  const cleaned = title.replace(/^#\d+\s*/, '').trim();
  if (!cleaned) return 'CP';

  const rawTokens = cleaned
    .split(/[\s\-_/·—(),.'’]+/)
    .map((token) => token.trim())
    .filter(Boolean);

  if (rawTokens.length === 0) return 'CP';

  const firstLower = rawTokens[0].toLowerCase();
  const secondToken = rawTokens[1];
  const secondLower = secondToken?.toLowerCase() ?? '';

  // Two-word brand prefixes such as "Dr. Brown's" or "Baby Brezza"
  if (firstLower === 'dr' && secondToken && /^[a-z]/i.test(secondToken)) {
    return `D${secondToken[0].toUpperCase()}`;
  }
  if (
    firstLower === 'baby' &&
    secondToken &&
    /^[a-z]/i.test(secondToken) &&
    !GENERIC_PRODUCT_WORDS.has(secondLower)
  ) {
    return `B${secondToken[0].toUpperCase()}`;
  }

  // Collect leading brand tokens before generic category words
  const brandTokens: string[] = [];
  for (const token of rawTokens) {
    const lower = token.toLowerCase();
    if (/^\d+$/.test(token)) break;
    if (brandTokens.length > 0 && GENERIC_PRODUCT_WORDS.has(lower)) break;
    if (brandTokens.length === 0 && GENERIC_PRODUCT_WORDS.has(lower)) continue;
    brandTokens.push(token);
    if (brandTokens.length === 2) break;
  }

  if (brandTokens.length >= 2) {
    const a = brandTokens[0].match(/[a-z0-9]/i)?.[0];
    const b = brandTokens[1].match(/[a-z0-9]/i)?.[0];
    if (a && b) return `${a}${b}`.toUpperCase();
  }

  const primary = brandTokens[0] ?? rawTokens[0];
  const latinLetters = primary.replace(/[^a-z]/gi, '');
  if (latinLetters.length >= 2) {
    return latinLetters.slice(0, 2).toUpperCase();
  }
  if (latinLetters.length === 1) {
    const nextAlpha = rawTokens[1]?.replace(/[^a-z]/gi, '')?.[0];
    return (nextAlpha ? `${latinLetters}${nextAlpha}` : latinLetters).toUpperCase();
  }

  // Fallback for CJK product titles
  const cjk = cleaned.match(/[\u4e00-\u9fff]/);
  if (cjk?.[0]) return cjk[0];

  return cleaned.slice(0, 2).toUpperCase();
}

export const ProductBadgeAvatar: React.FC<ProductBadgeAvatarProps> = ({
  title,
  isOwn = false,
  rank,
  size = 'sm',
}) => {
  const isTopCompetitor = !isOwn && rank === 1;
  const className = `os-prod-avatar os-prod-avatar--${size} ${isOwn ? 'is-own' : 'is-comp'}${
    isTopCompetitor ? ' is-top' : ''
  }`;
  const svgDim = size === 'md' ? 22 : 18;

  if (isOwn) {
    return (
      <span className={className} aria-hidden="true">
        <svg
          width={svgDim}
          height={svgDim}
          viewBox="0 0 24 24"
          fill="none"
          aria-hidden="true"
        >
          {/* Architectural KleanPal Pro tabletop washer-sterilizer silhouette */}
          <rect
            x="4"
            y="3.5"
            width="16"
            height="17"
            rx="3.2"
            fill="#EFF5FA"
            stroke="#2B4C78"
            strokeWidth="1.5"
          />
          {/* Clear upper chamber lid */}
          <path
            d="M4.75 7.5H19.25"
            stroke="#396397"
            strokeWidth="1.25"
            strokeLinecap="round"
          />
          {/* Minimalist inner bottle & spray column contour */}
          <path
            d="M10.2 9.8H13.8L14.6 11.4V14.4C14.6 14.95 14.15 15.4 13.6 15.4H10.4C9.85 15.4 9.4 14.95 9.4 14.4V11.4L10.2 9.8Z"
            fill="#DCE8F4"
            stroke="#396397"
            strokeWidth="1.2"
            strokeLinejoin="round"
          />
          {/* Base touch-control fascia */}
          <path
            d="M4.75 17.2H19.25"
            stroke="#2B4C78"
            strokeWidth="1.15"
            strokeOpacity="0.45"
          />
          <circle cx="12" cy="18.85" r="0.85" fill="#2B4C78" />
          <line
            x1="8.2"
            y1="18.85"
            x2="9.6"
            y2="18.85"
            stroke="#396397"
            strokeWidth="1.1"
            strokeLinecap="round"
          />
          <line
            x1="14.4"
            y1="18.85"
            x2="15.8"
            y2="18.85"
            stroke="#396397"
            strokeWidth="1.1"
            strokeLinecap="round"
          />
        </svg>
      </span>
    );
  }

  return (
    <span className={className} aria-hidden="true">
      {deriveBrandMonogram(title)}
    </span>
  );
};
