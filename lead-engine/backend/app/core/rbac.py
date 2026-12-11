"""Roles and permissions. Code checks permission strings, never role names, so roles can be tuned later."""

from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    supervisor = "supervisor"
    user = "user"


class Status(StrEnum):
    pending = "pending"
    active = "active"
    rejected = "rejected"
    disabled = "disabled"


ALL_PERMISSIONS = {
    "users.read",  # see users (supervisor: own team)
    "users.manage",  # approve, change role, deactivate
    "org.manage",  # company profile
    "integrations.read",  # see which API keys are set (masked)
    "integrations.manage",  # set/replace/delete keys
    "models.manage",  # AI model profiles and routing
    "audit.read",  # audit log (supervisor: own team)
    "audit.read.all",
    "agents.control",  # start/pause/run now
    "agents.configure",  # prompts, schedules
    "leads.read.all",
    "leads.read.own",
    "leads.edit",  # stage, notes and details of the leads one can see
    "leads.assign",  # give a lead to someone
    "outreach.approve",
    "inbox.reply",
    "calls.log",
    "data.import",
    "data.export",
    "data.delete",
    "insights.read",
    "killswitch",
}

ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.admin: set(ALL_PERMISSIONS),
    Role.supervisor: {
        "users.read",
        "integrations.read",
        "audit.read",
        "agents.control",
        "agents.configure",
        "leads.read.all",
        "leads.read.own",
        "leads.edit",
        "leads.assign",
        "outreach.approve",
        "inbox.reply",
        "calls.log",
        "data.import",
        "data.export",
        "insights.read",
        "killswitch",
    },
    Role.user: {
        "leads.read.own",
        "leads.edit",
        "inbox.reply",
        "calls.log",
        "data.export",
        "insights.read",
    },
}

PLATFORM_PERMISSIONS = {"platform.manage"}


def permissions_for(role: str, is_platform_owner: bool = False) -> set[str]:
    perms = set(ROLE_PERMISSIONS.get(Role(role), set()))
    if is_platform_owner:
        perms |= PLATFORM_PERMISSIONS
    return perms
