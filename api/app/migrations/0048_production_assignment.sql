-- Director-to-production assignment, extending the existing opportunity rather
-- than creating a parallel project. Assignment history is recorded in the
-- shared audit log; these columns are the current state.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS assignee_id uuid REFERENCES users(id);
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS assigned_by uuid REFERENCES users(id);
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS assigned_at timestamptz;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS due_date timestamptz;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS priority text NOT NULL DEFAULT 'medium'
    CHECK (priority IN ('low', 'medium', 'high'));
