-- The device fingerprint is presented when the device redeems the pairing code,
-- not when the administrator creates the code.
ALTER TABLE worker_devices ALTER COLUMN fingerprint DROP NOT NULL;
