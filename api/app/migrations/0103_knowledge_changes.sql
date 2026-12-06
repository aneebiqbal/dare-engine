-- Make the three times a stored finding has explicit, separate meanings:
--
--   published_at / observed_at  when the source itself says the thing happened
--   retrieved_at                when we last fetched a copy that said it
--   content_changed_at          when the words we hold last actually changed
--
-- A refresh that downloads the same article therefore refreshes ``retrieved_at``
-- (honest revalidation) but must NOT touch ``published_at`` — an old discovery
-- cannot become a new one because we looked at it again.

ALTER TABLE evidence_items
    ADD COLUMN IF NOT EXISTS content_changed_at timestamptz;

CREATE INDEX IF NOT EXISTS evidence_content_changed_idx
    ON evidence_items (content_changed_at DESC)
    WHERE content_changed_at IS NOT NULL;
