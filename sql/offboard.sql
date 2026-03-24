-- Developer Offboarding SQL
-- Soft-deletes a user: deactivates account, removes roles and settings.
-- The User row is preserved for referential integrity (posts, comments, etc).
-- All operations are idempotent - safe to re-run.
--
-- Variables (injected by Python):
--   {email} - Developer email / username

DO $$$
DECLARE
  v_user_id TEXT;
  v_rows INT;
BEGIN
  SELECT id INTO v_user_id FROM "User" WHERE username = '{email}';

  IF v_user_id IS NULL THEN
    RAISE NOTICE 'No user found for: {email}';
    RETURN;
  END IF;

  RAISE NOTICE 'Found user: %s (ID: %s)', '{email}', v_user_id;

  -- Remove role assignments
  DELETE FROM "Role_User" WHERE user_id = v_user_id;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RAISE NOTICE 'Removed %s role assignment(s)', v_rows;

  -- Remove organization membership
  DELETE FROM "Org_User" WHERE user_id = v_user_id;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  RAISE NOTICE 'Removed %s org membership(s)', v_rows;

  -- Remove settings and contact info
  DELETE FROM "UserSettings" WHERE user_id = v_user_id;
  DELETE FROM "ContactInfo" WHERE user_id = v_user_id;
  RAISE NOTICE 'Removed settings and contact info';

  -- Soft-delete the user (preserve row for referential integrity)
  UPDATE "User"
  SET active = false,
      blocked = true,
      password_hash = '',
      updated_at = NOW(),
      deleted_at = NOW()
  WHERE id = v_user_id;
  RAISE NOTICE 'Deactivated user: {email}';

END
$$;
