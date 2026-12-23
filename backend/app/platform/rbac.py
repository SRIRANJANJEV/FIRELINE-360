"""Roles and permissions. The backend enforces these on every protected endpoint (require_permission)."""
from __future__ import annotations

SUPER_ADMIN, ORG_ADMIN, ANALYST, FIELD_OPERATOR, OBSERVER = "super_admin", "org_admin", "analyst", "field_operator", "observer"
ROLES = [SUPER_ADMIN, ORG_ADMIN, ANALYST, FIELD_OPERATOR, OBSERVER]
ROLE_LABEL = {SUPER_ADMIN: "Super admin", ORG_ADMIN: "Organisation admin", ANALYST: "Analyst", FIELD_OPERATOR: "Field operator",
              OBSERVER: "Observer"}
# Higher rank may manage lower rank. Nobody may grant a role above their own.
RANK = {SUPER_ADMIN: 50, ORG_ADMIN: 40, ANALYST: 30, FIELD_OPERATOR: 20, OBSERVER: 10}

PERMISSIONS: dict[str, str] = {
    "platform.admin": "Platform-wide administration and configuration",
    "orgs.read_all": "List and view every organisation",
    "orgs.manage": "Create organisations and change their status",
    "org.settings": "Edit own organisation profile and settings",
    "users.read": "View the organisation's user directory and activity",
    "users.manage": "Create users, assign roles, activate/deactivate, issue reset tokens",
    "audit.read": "Read the audit trail (own organisation; super admin: all)",
    "audit.verify": "Verify audit-chain integrity",
    "engine.read": "View monitoring, forecasts, simulation and reports",
    "assistant.use": "Use the AI assistant",
    "incidents.read_all": "View all incidents of the organisation",
    "incidents.read_assigned": "View incidents assigned to or created by the user",
    "incidents.create": "Create incidents (draft or reported)",
    "incidents.triage": "Move incidents through reporting and investigation",
    "incidents.confirm": "Confirm an incident (authorised personnel only)",
    "incidents.respond": "Operational status updates (active response / monitoring) on assigned incidents",
    "incidents.resolve": "Resolve, reopen and archive incidents",
    "incidents.assign": "Assign the responsible operator",
    "incidents.note": "Add notes, field observations and evidence references",
    "resources.assign": "Record resource assignments on incidents",
    "data.ingest": "Push station/IoT observations and trigger provider pulls",
    "models.manage": "Validate, approve and retire registered models (platform-wide)",
    "resources.read": "View the organisation's resource directory and assignments",
    "resources.manage": "Register and edit resources in the directory",
    "reports.generate": "Generate downloadable reports",
}

_ALL = set(PERMISSIONS)
ROLE_PERMISSIONS: dict[str, set[str]] = {
    SUPER_ADMIN: _ALL,
    ORG_ADMIN: _ALL - {"platform.admin", "orgs.read_all", "orgs.manage", "audit.verify", "models.manage"},
    ANALYST: {"engine.read", "assistant.use", "incidents.read_all", "incidents.create", "incidents.triage", "incidents.note",
              "resources.read", "reports.generate"},
    FIELD_OPERATOR: {"engine.read", "assistant.use", "incidents.read_assigned", "incidents.create", "incidents.respond", "incidents.note",
                     "resources.assign", "resources.read"},
    OBSERVER: {"engine.read", "incidents.read_all", "resources.read"},
}


def has(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def can_grant(granter_role: str, target_role: str) -> bool:
    if target_role not in RANK:
        return False
    if granter_role == SUPER_ADMIN:
        return True
    return has(granter_role, "users.manage") and RANK[target_role] <= RANK[granter_role] and target_role != SUPER_ADMIN


def matrix() -> dict:
    return {"roles": [{"key": r, "label": ROLE_LABEL[r], "rank": RANK[r]} for r in ROLES], "permissions": PERMISSIONS,
            "grants": {r: sorted(ROLE_PERMISSIONS[r]) for r in ROLES}}
