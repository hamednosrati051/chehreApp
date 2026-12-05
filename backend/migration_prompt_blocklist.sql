-- Migration: prompt blocklist for the custom-prompt section («عکس سفارشی»).
-- Safe to run repeatedly (IF NOT EXISTS / ON DUPLICATE KEY).
-- Run on the server BEFORE (or with) the deploy; seed.py then fills the
-- 163 phrases idempotently (it also runs db.create_all(), so the table
-- would appear even without this file — this is the explicit path).
-- Never run against production from a dev machine; the coordinator runs it.

CREATE TABLE IF NOT EXISTS app_prompt_blocklist (
    id BIGINT NOT NULL AUTO_INCREMENT,
    phrase VARCHAR(255) NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_app_prompt_blocklist_phrase (phrase)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO app_settings (`key`, `value`)
VALUES ('prompt_filter_enabled', '1')
ON DUPLICATE KEY UPDATE `value` = `value`;
