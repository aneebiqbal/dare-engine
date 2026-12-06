-- Creator marks on workspace items (round 4, agent H).
--
--   ui_marks  one row per (user, kind, item, mark):
--             mark = 'archived'  the item leaves the active views (ideas, research
--                                runs, topics) and is listed under History, from
--                                where it can be restored. Nothing is deleted:
--                                the idea, run, evidence and every learning
--                                signal stay stored; restore removes the mark.
--             mark = 'favorite'  the idea the creator picked to make next (the
--                                journey's "favorite selected" step).
--             prior_status keeps the status an archived item had (a topic's
--             active/paused), so restore returns it unchanged.
--
-- Additive only: a new table, no change to existing rows. Code released before
-- this migration never reads it; the current code treats a missing table as
-- "no marks".
CREATE TABLE IF NOT EXISTS ui_marks (
  user_id uuid NOT NULL,
  channel_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('idea', 'run', 'topic')),
  ref_id uuid NOT NULL,
  mark text NOT NULL CHECK (mark IN ('archived', 'favorite')),
  prior_status text,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, kind, ref_id, mark)
);

CREATE INDEX IF NOT EXISTS ui_marks_channel_idx ON ui_marks (channel_id, mark);
