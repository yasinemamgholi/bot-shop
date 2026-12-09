p="docs/DEVELOPMENT_ROADMAP.md"
s=open(p,encoding="utf-8").read()
s=s.replace("| 9 | Admin management UI | |","| 9 | Admin management UI | implemented (319 tests pass) — see docs/RBAC.md; awaiting your review |")
open(p,"w",encoding="utf-8").write(s)
p="docs/RBAC.md"
s=open(p,encoding="utf-8").read()
i=s.index("## Not in this phase")
s=s[:i]+"""## Admin UI (Phase 9)

`/admin` -> "ادمین‌ها" (ADMIN_MANAGE) and "نقش‌ها" (ROLE_MANAGE); handlers in `handlers/admin/staff.py`, screens in `views/staff_admin.py`.
- Admins: list, card (roles + effective permissions), activate/deactivate, remove (with confirmation), per-admin role toggles.
- Adding an admin is OWNER only, by NUMERIC Telegram id (Persian digits accepted), roles chosen with toggles, cap enforced.
- Roles: create (name), per-permission toggle (grouped two per row; permissions the actor lacks are shown locked and the service refuses them anyway), delete with confirmation.
- Affected admins get a bot message AFTER the commit (added / access changed / removed); a failed send never rolls back the change.
- UI visibility is a hint only: every action re-runs the RbacService rules (no self edit, no escalation, owner untouchable, subset rule, advisory-locked cap).
"""
open(p,"w",encoding="utf-8").write(s)
