-- Device-reported runtime state for the local worker (additive).
--
-- A paired device sends, with each heartbeat, what it actually probed on its
-- own machine: Ollama reachability and model inventory, loaded models, MLX
-- bridge health, FFmpeg, memory and the job it is executing. The cloud stores
-- the validated report verbatim and derives model states from it; nothing here
-- is ever executed.
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS runtime jsonb;
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS runtime_at timestamptz;
