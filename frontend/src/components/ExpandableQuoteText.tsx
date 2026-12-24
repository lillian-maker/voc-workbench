import React, { useState } from 'react';
import { WORKBENCH_CONFIG } from '../config/workbenchConfig';
import { SageButton } from './ui/SageButton';

export interface ExpandableQuoteTextProps {
  text: string;
  /** Number of visible lines when collapsed (default 3 for compact cards, 4 for full cards). */
  lines?: 2 | 3 | 4;
  /** Character length threshold above which the inline expand/collapse toggle renders. */
  collapseThreshold?: number;
  className?: string;
  /** Wrap text in Chinese quotation marks when true. */
  quoted?: boolean;
  /** Optional multilingual original quote shown above the Chinese translation in Product lens. */
  originalText?: string | null;
}

/**
 * Shared quote clamp & expand component reused across Overview risk rows,
 * opportunity cards, and detail quote cards so long buyer quotes never get
 * hard-chopped mid-sentence and always wrap cleanly across viewports.
 */
export const ExpandableQuoteText: React.FC<ExpandableQuoteTextProps> = ({
  text,
  lines = 3,
  collapseThreshold = WORKBENCH_CONFIG.quoteCollapseChars.compactRow,
  className = '',
  quoted = true,
  originalText = null,
}) => {
  const [expanded, setExpanded] = useState(false);
  const cleaned = text.trim();
  if (!cleaned) return null;
  const cleanedOrig = originalText && originalText.trim() && originalText.trim() !== cleaned ? originalText.trim() : null;
  const isLong =
    cleaned.length > collapseThreshold ||
    cleaned.includes('\n') ||
    Boolean(cleanedOrig && cleanedOrig.length > collapseThreshold);
  const displayText = quoted ? `“${cleaned}”` : cleaned;
  const clampClass = !expanded && isLong ? `quote-clamp-${lines}` : '';

  return (
    <div className={`expandable-quote-wrap ${className}`.trim()}>
      {cleanedOrig && (
        <span className={`expandable-quote-orig ${clampClass}`.trim()}>
          “{cleanedOrig}”
        </span>
      )}
      <span className={`expandable-quote-text ${clampClass}`.trim()}>{displayText}</span>
      {isLong && (
        <SageButton
          variant="inline-link"
          className="expandable-quote-toggle"
          aria-expanded={expanded}
          onClick={(e) => {
            e.stopPropagation();
            setExpanded((prev) => !prev);
          }}
        >
          {expanded ? '收起' : '展开全文'}
        </SageButton>
      )}
    </div>
  );
};
