-- Migration: «عکس سفارشی» step 2 — user_prompt + custom_prompt_coins.
-- Run ONCE on the server BEFORE (or with) the deploy.
-- MySQL has no ADD COLUMN IF NOT EXISTS: if the column already exists
-- the ALTER fails with "Duplicate column name" — verify with SHOW COLUMNS
-- and continue. The setting insert is idempotent (keeps an existing value).
-- Never run against production from a dev machine; the coordinator runs it.

ALTER TABLE app_generations ADD COLUMN user_prompt TEXT NULL;

INSERT INTO app_settings (`key`, `value`)
VALUES ('custom_prompt_coins', '10')
ON DUPLICATE KEY UPDATE `value` = `value`;
