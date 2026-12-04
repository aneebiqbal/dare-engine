-- Every research run records the exact channel intelligence it was planned
-- against: the persona, strategy and context versions, and the approved
-- strategy proposal. Before this a run read the LIVE channel record, so an
-- idea could not be explained ("which strategy produced this?") or reproduced.
--
-- A BEFORE INSERT trigger stamps them, so every insert path (topic runs,
-- resumed runs, daily and batch research) is covered without each caller
-- having to remember. A run without a channel keeps NULLs: there was no
-- channel intelligence to record. Existing rows are left NULL (unknown), never
-- back-filled with today's versions, which would be a false provenance.

ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS persona_version integer;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS strategy_version integer;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS context_version integer;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS strategy_proposal_id uuid;

CREATE OR REPLACE FUNCTION research_runs_stamp_intelligence() RETURNS trigger AS $$
BEGIN
    IF NEW.channel_id IS NOT NULL THEN
        SELECT c.persona_version, c.strategy_version, c.context_version
          INTO NEW.persona_version, NEW.strategy_version, NEW.context_version
          FROM creator_channels c
         WHERE c.id = NEW.channel_id;
        SELECT p.id INTO NEW.strategy_proposal_id
          FROM channel_strategy_proposals p
         WHERE p.channel_id = NEW.channel_id AND p.status = 'approved'
         ORDER BY p.approved_at DESC NULLS LAST
         LIMIT 1;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS research_runs_stamp_intelligence ON research_runs;
CREATE TRIGGER research_runs_stamp_intelligence
    BEFORE INSERT ON research_runs
    FOR EACH ROW EXECUTE FUNCTION research_runs_stamp_intelligence();
