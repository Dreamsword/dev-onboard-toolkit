-- Developer Elevation SQL
-- Grants admin role to an existing user.
-- Idempotent - safe to re-run.
--
-- Variables (injected by Python):
--   {email} - Developer email / username

DO $$
DECLARE
  v_user_id TEXT;
  v_org_id TEXT;
  v_next_id INT;
BEGIN
  SELECT id INTO v_user_id FROM "User" WHERE username = '{email}';

  IF v_user_id IS NULL THEN
    RAISE EXCEPTION 'No user found for: {email}. Run onboard first.';
  END IF;

  RAISE NOTICE 'Found user: %s (ID: %s)', '{email}', v_user_id;

  SELECT id INTO v_org_id FROM "Organization" LIMIT 1;
  IF v_org_id IS NULL THEN
    RAISE EXCEPTION 'No organization found in database';
  END IF;

  -- Admin role (role_id = 2)
  IF NOT EXISTS (
    SELECT 1 FROM "Role_User"
    WHERE user_id = v_user_id AND role_id = 2 AND org_id = v_org_id
  ) THEN
    SELECT COALESCE(MAX(id), 0) + 1 INTO v_next_id FROM "Role_User";
    INSERT INTO "Role_User" (id, user_id, role_id, org_id)
    VALUES (v_next_id, v_user_id, 2, v_org_id);
    RAISE NOTICE 'Assigned ADMIN role';
  ELSE
    RAISE NOTICE 'ADMIN role already assigned';
  END IF;

  -- Ensure org membership
  IF NOT EXISTS (
    SELECT 1 FROM "Org_User"
    WHERE user_id = v_user_id AND org_id = v_org_id
  ) THEN
    SELECT COALESCE(MAX(id), 0) + 1 INTO v_next_id FROM "Org_User";
    INSERT INTO "Org_User" (id, approved_at, org_id, created_at, user_id)
    VALUES (v_next_id, NOW(), v_org_id, NOW(), v_user_id);
    RAISE NOTICE 'Added to organization';
  ELSE
    RAISE NOTICE 'Already in organization';
  END IF;

END
$$;
