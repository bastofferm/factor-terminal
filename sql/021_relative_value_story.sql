-- 021_relative_value_story.sql — the AI story of a relative-value run.
--
-- Additive only: the main checkout shares this database.
--
-- A story is DeepSeek's macro-strategy note on one run: an executive summary, the
-- macro environment read from the run's regional indicators, the views with the
-- most pronounced signals and how to act on them, the portfolio implications and
-- a quantitative appendix. Like a summary (020) it is stored only after every
-- number in it was found in the data it was given. The figures the page sets
-- beside it (net exposures, the indicator table, the co-movements) are computed
-- from the run when it is served, not stored here.

CREATE TABLE IF NOT EXISTS relative_value_story (
    story_id           BIGSERIAL PRIMARY KEY,
    run_id             TEXT NOT NULL REFERENCES relative_value_run (run_id) ON DELETE CASCADE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    model              TEXT NOT NULL,
    payload_sha        TEXT NOT NULL,           -- the data the model was shown, hashed
    content            JSONB NOT NULL,
    attempts           INTEGER NOT NULL DEFAULT 1,
    prompt_tokens      INTEGER,
    cached_tokens      INTEGER,
    completion_tokens  INTEGER
);

CREATE INDEX IF NOT EXISTS idx_relative_value_story_run
    ON relative_value_story (run_id, created_at DESC);
