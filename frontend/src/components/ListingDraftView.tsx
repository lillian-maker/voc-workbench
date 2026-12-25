import React, { useMemo, useState } from 'react';
import { buildBrandListingDraft } from '../data/buyerMindset';
import { FindingItem } from '../data/mockData';
import { SageBadge } from './ui';

export interface ListingDraftViewProps {
  findings: FindingItem[];
  onCopySuccess?: (msg: string) => void;
}

export const ListingDraftView: React.FC<ListingDraftViewProps> = ({ findings, onCopySuccess }) => {
  const draft = useMemo(() => buildBrandListingDraft(findings), [findings]);
  const [activeChipId, setActiveChipId] = useState<string>(draft.chips[0]?.id ?? '');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const activeChip = draft.chips.find((c) => c.id === activeChipId) ?? draft.chips[0] ?? null;

  const copyText = (id: string, text: string, label: string) => {
    void navigator.clipboard?.writeText(text).catch(() => undefined);
    setCopiedId(id);
    window.setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 2200);
    onCopySuccess?.(label);
  };

  const handleCopyAllBullets = () => {
    const merged = draft.bullets
      .map(
        (b, i) =>
          `${i + 1}. ${b.headingEn} — ${b.bodyEn}\n   ${b.headingZh}：${b.bodyZh}（支撑原话 ${b.supportCount} 条）`
      )
      .join('\n\n');
    copyText('all', merged, '已复制全部 5 条中英五点卖点草案。');
  };

  return (
    <div className="listing-draft-shell stack-md" data-testid="drawer-listing-draft-panel">
      {/* 1. High-Frequency Buyer Selling-Point Chips */}
      <section className="listing-sec-card">
        <div className="listing-sec-head">
          <h4 className="listing-sec-title">1. 买家高频买点词（真实高星好评提取）</h4>
          <span className="listing-sec-hint">点击芯片预览支撑原话</span>
        </div>
        <div className="listing-chip-row" data-testid="listing-selling-chips">
          {draft.chips.map((chip) => {
            const selected = chip.id === activeChip?.id;
            return (
              <button
                key={chip.id}
                type="button"
                className={`listing-chip ${selected ? 'is-selected' : ''}`}
                data-testid={`listing-chip-${chip.id}`}
                onClick={() => setActiveChipId(chip.id)}
              >
                <span>{chip.labelZh}</span>
                <span className="listing-chip-en">{chip.labelEn}</span>
                <span className="listing-chip-count">{chip.count} 条</span>
              </button>
            );
          })}
        </div>
        {activeChip?.sampleQuote && (
          <div className="listing-chip-preview" data-testid="listing-chip-quote-preview">
            <div className="listing-chip-preview-meta">
              <span>
                支撑原话 · {activeChip.sampleQuote.platform}
                {activeChip.sampleQuote.countryCode ? ` ${activeChip.sampleQuote.countryCode}` : ''}
                {activeChip.sampleQuote.rating !== null ? ` · ${activeChip.sampleQuote.rating}★` : ''}
              </span>
              <span>{activeChip.sampleQuote.date}</span>
            </div>
            <p className="listing-preview-zh">{activeChip.sampleQuote.zh}</p>
            {activeChip.sampleQuote.original && activeChip.sampleQuote.original !== activeChip.sampleQuote.zh && (
              <p className="listing-preview-en">{activeChip.sampleQuote.original}</p>
            )}
          </div>
        )}
      </section>

      {/* 2. Amazon Listing 5 Bullets (Bilingual) + 3 Main Image Suggestions */}
      <section className="listing-sec-card">
        <div className="listing-sec-head">
          <h4 className="listing-sec-title">2. Amazon Listing 五点描述草案（中英对照）</h4>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            data-testid="copy-all-bullets-btn"
            onClick={handleCopyAllBullets}
          >
            {copiedId === 'all' ? '已复制全部 5 点' : '一键复制全部 5 点'}
          </button>
        </div>

        <div className="listing-bullets-list" data-testid="listing-bullets-list">
          {draft.bullets.map((b, idx) => (
            <div key={b.id} className="listing-bullet-item">
              <div className="listing-bullet-top">
                <div className="listing-bullet-title-wrap">
                  <span className="listing-bullet-num">0{idx + 1}</span>
                  <span className="listing-bullet-heading">{b.headingZh}</span>
                  <SageBadge variant="verified">{b.supportCount} 条原话支撑</SageBadge>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  data-testid={`copy-bullet-btn-${idx}`}
                  onClick={() =>
                    copyText(
                      b.id,
                      `${b.headingEn} — ${b.bodyEn}\n${b.headingZh}：${b.bodyZh}`,
                      `已复制第 ${idx + 1} 条五点卖点。`
                    )
                  }
                >
                  {copiedId === b.id ? '已复制' : '复制'}
                </button>
              </div>
              <p className="listing-bullet-en">
                <strong>{b.headingEn}</strong> — {b.bodyEn}
              </p>
              <p className="listing-bullet-zh">{b.bodyZh}</p>
            </div>
          ))}
        </div>

        <div className="listing-visual-box" data-testid="listing-visual-suggestions">
          <div className="listing-visual-head">主图 / A+ 视觉放大建议（3 项）</div>
          <div className="listing-visual-grid">
            {draft.visualSuggestions.map((vs) => (
              <div key={vs.title} className="listing-visual-item">
                <div className="listing-visual-title">{vs.title}</div>
                <p className="listing-visual-desc">{vs.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 3. Sage Anti-Negative-Review Compliance Checks */}
      <section className="listing-sec-card listing-sec-card--compliance" data-testid="listing-compliance-checks">
        <div className="listing-sec-head">
          <h4 className="listing-sec-title">3. 防差评合规避坑校验（交叉核验真实 P0 / P1）</h4>
          <span className="listing-sec-hint">自动预警夸大承诺风险</span>
        </div>
        <div className="listing-compliance-list">
          {draft.complianceChecks.map((cc) => (
            <div key={cc.id} className="listing-compliance-item">
              <div className="listing-compliance-top">
                <SageBadge variant="risk">{cc.badge}</SageBadge>
                <span className="listing-compliance-title">{cc.title}</span>
              </div>
              <p className="listing-compliance-desc">{cc.detail}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
