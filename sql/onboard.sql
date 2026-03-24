-- Developer Onboarding SQL
-- Creates or reactivates a user with admin role and default settings.
-- All operations are idempotent - safe to re-run.
--
-- Variables (injected by Python):
--   {email}         - Developer email / username
--   {first_name}    - First name
--   {last_name}     - Last name
--   {password_hash} - bcrypt hash of the password
--   {url_slug}      - URL-safe slug (e.g. "jane-doe")

DO $$$
DECLARE
  v_user_id TEXT;
  v_org_id TEXT;
  v_next_id INT;
BEGIN
  -- 1. Create or reactivate user
  SELECT id INTO v_user_id FROM "User" WHERE username = '{email}';

  IF v_user_id IS NULL THEN
    v_user_id := 'user-' || gen_random_uuid()::text;
    INSERT INTO "User" (
      id, first_name, last_name, username, password_hash, url,
      active, verified, blocked, created_at, updated_at
    ) VALUES (
      v_user_id, '{first_name}', '{last_name}', '{email}',
      '{password_hash}', '{url_slug}',
      true, false, false, NOW(), NOW()
    );
    RAISE NOTICE 'Created user: %s (ID: %s)', '{email}', v_user_id;
  ELSE
    UPDATE "User"
    SET active = true, blocked = false, deleted_at = NULL,
        password_hash = '{password_hash}', updated_at = NOW()
    WHERE id = v_user_id;
    RAISE NOTICE 'Reactivated user: %s (ID: %s)', '{email}', v_user_id;
  END IF;

  -- 2. Organization lookup (customize the name for your app)
  SELECT id INTO v_org_id FROM "Organization" LIMIT 1;
  IF v_org_id IS NULL THEN
    RAISE EXCEPTION 'No organization found in database';
  END IF;

  -- 3. Admin role assignment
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

  -- 4. Organization membership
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

  -- 5. Default settings (customize for your schema)
  IF NOT EXISTS (SELECT 1 FROM "UserSettings" WHERE user_id = v_user_id) THEN
    INSERT INTO "UserSettings" (user_id, notifications_enabled, theme)
    VALUES (v_user_id, true, 'default');
    RAISE NOTICE 'Created default settings';
  END IF;

  -- 6. Contact info
  IF NOT EXISTS (SELECT 1 FROM "ContactInfo" WHERE user_id = v_user_id) THEN
    SELECT COALESCE(MAX(id), 0) + 1 INTO v_next_id FROM "ContactInfo";
    INSERT INTO "ContactInfo" (id, email, user_id)
    VALUES (v_next_id, '{email}', v_user_id);
    RAISE NOTICE 'Created contact info';
  END IF;

END
$$;
