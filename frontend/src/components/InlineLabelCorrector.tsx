import React, { useState } from 'react';
import { getThemes, postCorrectLabel, ThemeCatalogItem } from '../api/client';
import { failureToastMessage } from './StateView';

let cachedThemes: ThemeCatalogItem[] | null = null;

interface Props {
  voiceId: string;
  currentThemeId?: string | null;
  currentSentiment?: string | null;
  claimId?: string;
  onCorrected?: (themeNameCn: string, sentiment: string) => void;
}

export const InlineLabelCorrector: React.FC<Props> = ({
  voiceId,
  currentThemeId,
  currentSentiment,
  claimId,
  onCorrected,
}) => {
  const [open, setOpen] = useState(false);
  const [themes, setThemes] = useState<ThemeCatalogItem[]>(cachedThemes ?? []);
  const [loadingThemes, setLoadingThemes] = useState(false);
  const [themeId, setThemeId] = useState<string>(currentThemeId || 'THM-PQ-01');
  const [sentiment, setSentiment] = useState<'negative' | 'neutral' | 'positive'>(
    currentSentiment === 'positive' || currentSentiment === 'neutral' ? currentSentiment : 'negative'
  );
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ text: string; ok: boolean } | null>(null);

  const toggleOpen = async () => {
    const next = !open;
    setOpen(next);
    if (next && themes.length === 0) {
      setLoadingThemes(true);
      const res = await getThemes();
      setLoadingThemes(false);
      if (res.data?.themes) {
        cachedThemes = res.data.themes;
        setThemes(res.data.themes);
        if (!currentThemeId && res.data.themes.length > 0) {
          setThemeId(res.data.themes[0].theme_id);
        }
      }
    }
  };

  const handleSave = async () => {
    if (!themeId) return;
    setSaving(true);
    setStatus(null);
    const res = await postCorrectLabel({
      voice_id: voiceId,
      previous_theme_id: currentThemeId ?? undefined,
      theme_id: themeId,
      sentiment,
      claim_id: claimId ?? voiceId,
    });
    setSaving(false);
    if (res.status === 200 && res.data) {
      setStatus({
        text: `已人工改判为「${res.data.theme_name_cn}」（${sentiment === 'negative' ? '负面' : sentiment === 'positive' ? '正面' : '中性'}），统计已实时重算。`,
        ok: true,
      });
      setOpen(false);
      onCorrected?.(res.data.theme_name_cn, res.data.sentiment);
      return;
    }
    setStatus({
      text: failureToastMessage(res.kind, '未能保存标签修改。'),
      ok: false,
    });
  };

  return (
    <div style={{ marginTop: 6 }}>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ border: '1px solid var(--border-hairline)', fontSize: 12 }}
          aria-expanded={open}
          onClick={() => void toggleOpen()}
        >
          {open ? '收起改判' : '人工纠正标签'}
        </button>
        {status && (
          <span
            role="status"
            style={{
              fontSize: 'var(--text-xs)',
              color: status.ok ? 'var(--status-success)' : 'var(--status-danger)',
              fontWeight: 500,
            }}
          >
            {status.text}
          </span>
        )}
      </div>
      {open && (
        <div
          className="card-subtle row"
          style={{ marginTop: 6, padding: '8px 10px', gap: 8, flexWrap: 'wrap' }}
        >
          <select
            className="slice-select"
            aria-label="选择正确主题"
            value={themeId}
            disabled={loadingThemes}
            onChange={(e) => setThemeId(e.target.value)}
            style={{ maxWidth: 240 }}
          >
            {themes.length === 0 ? (
              <option value={themeId}>正在读取主题列表…</option>
            ) : (
              themes.map((t) => (
                <option key={t.theme_id} value={t.theme_id}>
                  {t.name_cn}
                </option>
              ))
            )}
          </select>
          <select
            className="slice-select"
            aria-label="选择情感极性"
            value={sentiment}
            onChange={(e) => setSentiment(e.target.value as 'negative' | 'neutral' | 'positive')}
          >
            <option value="negative">负面</option>
            <option value="neutral">中性</option>
            <option value="positive">正面</option>
          </select>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={saving || loadingThemes}
            onClick={() => void handleSave()}
          >
            {saving ? '保存中…' : '保存并重算指标'}
          </button>
        </div>
      )}
    </div>
  );
};
