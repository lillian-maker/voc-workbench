import React, { useState } from 'react';
import { getThemes, postCorrectLabel, ThemeCatalogItem } from '../api/client';
import { failureToastMessage } from './StateView';
import { SageButton, SageSelect, SageSelectOption } from './ui';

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
        <SageButton
          variant="inline-link"
          aria-expanded={open}
          onClick={() => void toggleOpen()}
        >
          {open ? '收起改判' : '人工纠正标签'}
        </SageButton>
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
          <SageSelect
            ariaLabel="选择正确主题"
            value={themeId}
            options={
              themes.length === 0
                ? [{ value: themeId, label: '正在读取主题列表…', disabled: true } as SageSelectOption]
                : themes.map((t) => ({ value: t.theme_id, label: t.name_cn }))
            }
            onChange={setThemeId}
          />
          <SageSelect
            ariaLabel="选择情感极性"
            value={sentiment}
            options={[
              { value: 'negative', label: '负面' },
              { value: 'neutral', label: '中性' },
              { value: 'positive', label: '正面' },
            ]}
            onChange={(val) => setSentiment(val as 'negative' | 'neutral' | 'positive')}
          />
          <SageButton
            variant="primary"
            size="sm"
            disabled={saving || loadingThemes}
            onClick={() => void handleSave()}
          >
            {saving ? '保存中…' : '保存并重算指标'}
          </SageButton>
        </div>
      )}
    </div>
  );
};
