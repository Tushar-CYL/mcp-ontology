"""Transaction-local tenant and role for row-level security.

Superusers bypass RLS. The read-only reporting role does not.
"""

from __future__ import annotations


def set_request_scope(con, *, tenant_id: str, role: str) -> None:
    con.execute(
        "SELECT set_config('app.current_tenant_id', %s, true)",
        [tenant_id],
    )
    con.execute(
        "SELECT set_config('app.current_role', %s, true)",
        [role],
    )
