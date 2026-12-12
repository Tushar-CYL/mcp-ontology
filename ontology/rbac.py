"""Who may certify, publish, approve — one place for ontology RBAC.

Roles (``eo_roles`` + owner):

* **viewer**   — read only
* **editor**   — edit draft, submit for review, certify terms/metrics
* **approver** — certify ontology, publish, approve same-as, graph Solve
* **owner**    — full capabilities (treated as approver+)

When the ontology has no owner and the caller is anonymous, capabilities stay
open so local demos and existing tests keep working. As soon as an owner or
role exists, checks apply.
"""

from __future__ import annotations

from ontology import registry as reg

ROLE_RANK = {"viewer": 1, "editor": 2, "approver": 3}

# Minimum role rank required for each capability.
CAP_RANK = {
    "read": 1,
    "edit": 2,
    "submit": 2,
    "certify_term": 2,
    "certify_metric": 2,
    "certify": 3,
    "certify_self": 3,
    "publish": 3,
    "approve_same_as": 3,
    "resolve_graph": 3,
    "grant_role": 3,
}

ALL_CAPS = tuple(CAP_RANK.keys())


class Forbidden(PermissionError):
    """The signed-in person may not do this."""


def role_of(graph, ontology_id: str, email: str | None) -> str | None:
    """Effective role: owner → approver; else eo_roles; else None."""
    email = reg._norm_email(email)
    if not email:
        return None
    owner = reg.owner_of(graph, ontology_id)
    if owner and owner == email:
        return "approver"
    for r in reg.roles(graph, ontology_id):
        if reg._norm_email(r.get("user")) == email:
            role = str(r.get("role") or "").strip().lower()
            return role if role in ROLE_RANK else None
    return None


def _open_access(graph, ontology_id: str) -> bool:
    """No owner and no grants — bootstrap / demo mode."""
    owner = reg.owner_of(graph, ontology_id)
    if owner:
        return False
    return not reg.roles(graph, ontology_id)


def can(graph, ontology_id: str, email: str | None, capability: str) -> bool:
    """May this person use ``capability`` on this ontology?"""
    need = CAP_RANK.get(capability)
    if need is None:
        return False
    email = reg._norm_email(email)
    if not email:
        # Unscoped API (no signed-in user): allow only when ontology is open.
        return _open_access(graph, ontology_id) or capability == "read"
    if _open_access(graph, ontology_id):
        return True
    role = role_of(graph, ontology_id, email)
    if role is None:
        # Signed in but not owner/granted: read if require_access already passed
        # (shared published / listed). Mutating caps denied.
        return capability == "read"
    return ROLE_RANK[role] >= need


def require(graph, ontology_id: str, email: str | None, capability: str) -> None:
    if can(graph, ontology_id, email, capability):
        return
    role = role_of(graph, ontology_id, email) or "none"
    need = CAP_RANK.get(capability, 3)
    need_name = next((name for name, rank in ROLE_RANK.items() if rank == need), "approver")
    raise Forbidden(
        f"Your role ({role}) cannot {capability.replace('_', ' ')} on this ontology. "
        f"Need {need_name} or higher."
    )


def capabilities(graph, ontology_id: str, email: str | None) -> dict:
    """What the UI should enable for this viewer."""
    email = reg._norm_email(email)
    role = role_of(graph, ontology_id, email)
    open_ = _open_access(graph, ontology_id)
    caps = [c for c in ALL_CAPS if can(graph, ontology_id, email, c)]
    return {
        "role": role if role else ("open" if open_ or not email else "none"),
        "email": email or "",
        "open_access": open_,
        "capabilities": caps,
        "can_certify": "certify" in caps or "certify_self" in caps,
        "can_publish": "publish" in caps,
        "can_approve": "approve_same_as" in caps,
        "can_edit": "edit" in caps,
    }
