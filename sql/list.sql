-- List Active Developers
-- Shows all active, non-blocked users with their roles and last login.

SELECT
  u.username AS email,
  u.first_name || ' ' || u.last_name AS name,
  CASE WHEN ru.role_id = 2 THEN 'ADMIN' ELSE 'USER' END AS role,
  u.active,
  u.created_at::date AS onboarded,
  u.updated_at::date AS last_updated
FROM "User" u
LEFT JOIN "Role_User" ru ON ru.user_id = u.id
WHERE u.active = true
  AND u.blocked = false
  AND u.deleted_at IS NULL
ORDER BY u.created_at DESC;
