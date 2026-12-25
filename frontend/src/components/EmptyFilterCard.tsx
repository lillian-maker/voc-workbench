import React from 'react';
import type { SliceFilters } from '../api/client';
import { localizeDomainCn } from '../config/workbenchConfig';

const CHANNEL_LABELS: Record<string, string> = {
  review: '公开评论',
  social: '社区讨论',
  private_all: '全部私有渠道',
  service_ticket: '客服工单',
  return: '退货原因',
};

export function formatActiveFilterTags(filters: SliceFilters): string[] {
  const tags: string[] = [];
  if (filters.window_days) tags.push(`近 ${filters.window_days} 天`);
  if (filters.country) tags.push(`站点 ${filters.country}`);
  if (filters.source_domain) {
    tags.push(CHANNEL_LABELS[filters.source_domain] || localizeDomainCn(filters.source_domain));
  }
  if (!filters.include_vine) tags.push('排除 Vine 评论');
  return tags;
}

export interface EmptyFilterCardProps {
  subject: string;
  detail: string;
  filters: SliceFilters;
  onReset: () => void;
  embossed?: boolean;
  testId?: string;
  resetTestId?: string;
}

export const EmptyFilterCard: React.FC<EmptyFilterCardProps> = ({
  subject,
  detail,
  filters,
  onReset,
  embossed = false,
  testId,
  resetTestId,
}) => {
  const tags = formatActiveFilterTags(filters);
  const body = (
    <div className="os-cabin-empty" data-testid={testId}>
      <div className="os-cabin-empty-icon" aria-hidden="true">
        ○
      </div>
      <h2 className="os-cabin-empty-title">当前筛选条件下暂无匹配{subject}</h2>
      <p className="os-cabin-empty-desc">
        <span>已应用筛选：{tags.length > 0 ? tags.join(' · ') : '当前条件组合'}</span>
        <br />
        <span>{detail}</span>
      </p>
      <div className="os-cabin-empty-actions">
        <button
          type="button"
          className="os-pill-primary is-sm"
          data-testid={resetTestId}
          onClick={onReset}
        >
          重置筛选
        </button>
      </div>
    </div>
  );
  if (embossed) {
    return <div className="os-embossed-card os-empty-filter-shell">{body}</div>;
  }
  return body;
};
