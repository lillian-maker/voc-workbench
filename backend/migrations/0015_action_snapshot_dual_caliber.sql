-- Migration 0015: Record both public-review apples-to-apples and all-channel baselines in handoff snapshots (Stage 1-6).

ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_public_rate_pct REAL;
ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_public_numerator INTEGER;
ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_public_samples INTEGER;
ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_all_channel_rate_pct REAL;
ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_all_channel_numerator INTEGER;
ALTER TABLE action_handoff_snapshots ADD COLUMN baseline_all_channel_samples INTEGER;
