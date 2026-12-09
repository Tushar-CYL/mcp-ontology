"""Governed business Actions: the only path that changes operational records.

Inspired by nano-onto's Actions model and the governance ideas in open-ontologies
(plan → blast radius → apply), Semantica (decision provenance) and TrustGraph
(policy + audit on the same store):

* every write goes through a named action
* deny rules block; approval rules hold for another role
* dry-run shows the rule trace without writing
* nobody can approve their own request
* every outcome is audited

Catalogues ship for ``cpg``, ``pharma`` and ``retail``. Actions bind to the
connected ontology's tables when a matching Thing exists.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from knowledge_graph.build import table_ref

INDUSTRIES = ("cpg", "pharma", "retail")

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS act_approvals ("
    " id TEXT PRIMARY KEY, ontology_id TEXT, industry TEXT, action_id TEXT,"
    " record_id TEXT, record_label TEXT, payload TEXT, set_fields TEXT,"
    " needed_role TEXT, requested_by TEXT, requested_by_role TEXT,"
    " status TEXT, decided_by TEXT, decided_at TEXT, note TEXT, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS act_audit ("
    " id TEXT PRIMARY KEY, ontology_id TEXT, industry TEXT, action_id TEXT,"
    " record_id TEXT, outcome TEXT, by_user TEXT, by_role TEXT, detail TEXT,"
    " at_ts TEXT)",
)


class ActionError(ValueError):
    """Rejected action: unknown id, missing record, bad role, etc."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def ensure_schema(graph) -> None:
    with graph.lock:
        for stmt in _SCHEMA:
            graph.con.execute(stmt)


# -- roles & people (demo identity; no sign-in) -------------------------------- #

ROLES: dict[str, list[dict]] = {
    "cpg": [
        {"id": "formulator", "label": "Formulator"},
        {"id": "quality_assurance", "label": "Quality assurance"},
        {"id": "plant_manager", "label": "Plant manager"},
        {"id": "regulatory", "label": "Regulatory"},
        {"id": "procurement", "label": "Procurement"},
        {"id": "manufacturing", "label": "Manufacturing"},
    ],
    "pharma": [
        {"id": "medical", "label": "Medical / clinical"},
        {"id": "quality", "label": "Quality (QP)"},
        {"id": "pharmacovigilance", "label": "Pharmacovigilance"},
        {"id": "regulatory", "label": "Regulatory affairs"},
        {"id": "supply", "label": "Clinical supply"},
        {"id": "market_access", "label": "Market access"},
    ],
    "retail": [
        {"id": "buyer", "label": "Buyer"},
        {"id": "merchandiser", "label": "Merchandiser"},
        {"id": "category_manager", "label": "Category manager"},
        {"id": "store_ops", "label": "Store operations"},
        {"id": "finance", "label": "Finance"},
        {"id": "logistics", "label": "Logistics"},
    ],
}

PEOPLE: dict[str, list[dict]] = {
    "cpg": [
        {"id": "amy", "name": "Amy", "role": "formulator"},
        {"id": "quinn", "name": "Quinn", "role": "quality_assurance"},
        {"id": "pete", "name": "Pete", "role": "plant_manager"},
        {"id": "rina", "name": "Rina", "role": "regulatory"},
        {"id": "morgan", "name": "Morgan", "role": "procurement"},
        {"id": "pam", "name": "Pam", "role": "manufacturing"},
    ],
    "pharma": [
        {"id": "mira", "name": "Mira", "role": "medical"},
        {"id": "quentin", "name": "Quentin", "role": "quality"},
        {"id": "vera", "name": "Vera", "role": "pharmacovigilance"},
        {"id": "raj", "name": "Raj", "role": "regulatory"},
        {"id": "sam", "name": "Sam", "role": "supply"},
        {"id": "lena", "name": "Lena", "role": "market_access"},
    ],
    "retail": [
        {"id": "blake", "name": "Blake", "role": "buyer"},
        {"id": "mei", "name": "Mei", "role": "merchandiser"},
        {"id": "cara", "name": "Cara", "role": "category_manager"},
        {"id": "omar", "name": "Omar", "role": "store_ops"},
        {"id": "finn", "name": "Finn", "role": "finance"},
        {"id": "zoe", "name": "Zoe", "role": "logistics"},
    ],
}

# Thing-name synonyms used to bind an action entity to ontology tables.
_ENTITY_ALIASES: dict[str, tuple[str, ...]] = {
    "formula": ("formula", "product formula", "formulation", "recipe"),
    "batch": ("batch", "lot", "production batch"),
    "claim": ("claim", "product claim", "label claim"),
    "supplier": ("supplier", "vendor", "trading partner"),
    "production_order": ("production order", "work order", "manufacturing order"),
    "quality_check": ("quality check", "quality control", "qc", "inspection"),
    "product": ("product", "sku", "finished good", "item"),
    "protocol": ("protocol", "study protocol", "clinical protocol"),
    "deviation": ("deviation", "non conformance", "nonconformance", "capa"),
    "safety_signal": ("safety signal", "signal", "adverse event"),
    "assortment": ("assortment", "range", "category assortment"),
    "promotion": ("promotion", "promo", "campaign"),
    "purchase_order": ("purchase order", "po", "order"),
    "return": ("return", "customer return", "rma"),
    "markdown": ("markdown", "price change", "price reduction"),
}


def _rule(effect: str, when: str, message: str, role: str = "",
          policy: str = "") -> dict:
    return {"effect": effect, "when": when, "message": message,
            "role": role, "policy": policy}


def _action(aid: str, label: str, entity: str, description: str,
            runners: list[str], set_fields: dict, rules: list[dict],
            id_field: str = "", status_field: str = "",
            label_field: str = "") -> dict:
    return {
        "id": aid, "label": label, "entity": entity,
        "description": description, "runners": runners,
        "set": set_fields, "rules": rules,
        "id_field": id_field, "status_field": status_field,
        "label_field": label_field,
    }


def _cpg_actions() -> list[dict]:
    return [
        _action(
            "approve_formula", "Approve a formula", "formula",
            "Move a Draft or In Trial formula to Approved. In-trial formulas need plant manager sign-off.",
            ["formulator", "quality_assurance", "plant_manager"],
            {"status": "Approved"},
            [
                _rule("deny", "status == 'Retired'",
                      "Retired formulas cannot be approved"),
                _rule("deny", "status == 'Approved' or status == 'Scaled Up'",
                      "Formula is already approved or scaled up"),
                _rule("approval", "status == 'In Trial'",
                      "Formulas in trial need plant manager approval",
                      role="plant_manager",
                      policy="Formulas leaving trial require plant manager "
                             "sign-off before release to manufacturing. — cpg-rd-policy.md"),
            ],
            id_field="formula_id", status_field="status",
            label_field="formula_code"),
        _action(
            "submit_formula_for_trial", "Submit formula for trial", "formula",
            "Move a Draft formula into In Trial.",
            ["formulator"],
            {"status": "In Trial"},
            [
                _rule("deny", "status != 'Draft'",
                      "Only draft formulas can be submitted for trial"),
            ],
            id_field="formula_id", status_field="status",
            label_field="formula_code"),
        _action(
            "approve_claim", "Approve a product claim", "claim",
            "Regulatory approval of a marketing or label claim.",
            ["regulatory"],
            {"approved": "Y"},
            [
                _rule("deny", "approved == 'Y'",
                      "Claim is already approved"),
            ],
            id_field="claim_id", status_field="approved",
            label_field="claim_text"),
        _action(
            "approve_supplier", "Approve a supplier", "supplier",
            "Mark a supplier as approved for sourcing. High-risk suppliers need plant manager approval.",
            ["procurement", "plant_manager"],
            {"approved": "Y"},
            [
                _rule("deny", "approved == 'Y'",
                      "Supplier is already approved"),
                _rule("approval", "risk_rating == 'High'",
                      "High-risk suppliers require plant manager approval",
                      role="plant_manager",
                      policy="Suppliers rated High risk require plant manager "
                             "approval before use. — cpg-sourcing-policy.md"),
            ],
            id_field="supplier_id", status_field="approved",
            label_field="supplier_name"),
        _action(
            "suspend_supplier", "Suspend a supplier", "supplier",
            "Remove approval from a supplier so it cannot be used for new materials.",
            ["procurement", "plant_manager"],
            {"approved": "N"},
            [],
            id_field="supplier_id", status_field="approved",
            label_field="supplier_name"),
        _action(
            "release_batch", "Release a batch", "batch",
            "Release a batch from hold/quarantine into Released disposition. Failed QC blocks release.",
            ["quality_assurance", "plant_manager"],
            {"disposition": "Released"},
            [
                _rule("deny", "qc_result == 'Fail'",
                      "Batch cannot be released after a failed quality check",
                      policy="A failed QC result blocks batch release. — cpg-quality-policy.md"),
                _rule("deny", "disposition == 'Released'",
                      "Batch is already released"),
                _rule("deny", "disposition == 'Rejected'",
                      "Rejected batches cannot be released"),
                _rule("approval", "disposition == 'On Hold'",
                      "Batches on hold need plant manager release",
                      role="plant_manager"),
            ],
            id_field="batch_id", status_field="disposition"),
        _action(
            "hold_batch", "Place a batch on hold", "batch",
            "Place a batch on hold pending investigation.",
            ["quality_assurance", "manufacturing", "plant_manager"],
            {"disposition": "On Hold"},
            [
                _rule("deny", "disposition == 'Rejected'",
                      "Rejected batches stay rejected"),
            ],
            id_field="batch_id", status_field="disposition"),
        _action(
            "release_production_order", "Release a production order",
            "production_order",
            "Move a Planned production order to Released.",
            ["manufacturing", "plant_manager"],
            {"status": "Released"},
            [
                _rule("deny", "status != 'Planned'",
                      "Only planned orders can be released"),
            ],
            id_field="production_order_id", status_field="status"),
        _action(
            "cancel_production_order", "Cancel a production order",
            "production_order",
            "Cancel a planned or released production order.",
            ["manufacturing", "plant_manager"],
            {"status": "Cancelled"},
            [
                _rule("deny", "status == 'Completed'",
                      "Completed orders cannot be cancelled"),
                _rule("approval", "status == 'Released'",
                      "Cancelling a released order needs plant manager approval",
                      role="plant_manager"),
            ],
            id_field="production_order_id", status_field="status"),
    ]


def _pharma_actions() -> list[dict]:
    return [
        _action(
            "approve_protocol", "Approve a study protocol", "protocol",
            "Approve a clinical or stability protocol for execution.",
            ["medical", "regulatory"],
            {"status": "Approved"},
            [
                _rule("deny", "status == 'Approved'",
                      "Protocol is already approved"),
                _rule("deny", "status == 'Retired' or status == 'Superseded'",
                      "Retired protocols cannot be approved"),
                _rule("approval", "status == 'In Review'",
                      "Protocols in review need regulatory co-sign",
                      role="regulatory",
                      policy="Protocol approval requires medical and regulatory sign-off."),
            ],
            id_field="protocol_id", status_field="status",
            label_field="protocol_name"),
        _action(
            "release_gmp_batch", "Release a GMP batch", "batch",
            "Qualified Person release of a GMP batch.",
            ["quality"],
            {"disposition": "Released"},
            [
                _rule("deny", "disposition == 'Released'",
                      "Batch is already released"),
                _rule("deny", "disposition == 'Rejected'",
                      "Rejected batches cannot be released"),
                _rule("approval", "disposition == 'On Hold'",
                      "On-hold GMP batches need medical review",
                      role="medical"),
            ],
            id_field="batch_id", status_field="disposition"),
        _action(
            "hold_gmp_batch", "Hold a GMP batch", "batch",
            "Place a GMP batch on quality hold.",
            ["quality", "pharmacovigilance"],
            {"disposition": "On Hold"},
            [
                _rule("deny", "disposition == 'On Hold'",
                      "Batch is already on hold"),
            ],
            id_field="batch_id", status_field="disposition"),
        _action(
            "approve_label", "Approve a label / claim", "claim",
            "Approve product labelling or a promotional claim.",
            ["regulatory"],
            {"approved": "Y"},
            [
                _rule("deny", "approved == 'Y'",
                      "Label is already approved"),
                _rule("approval", "claim_type == 'Health' or claim_type == 'Indication'",
                      "Indication claims need medical co-sign",
                      role="medical"),
            ],
            id_field="claim_id", status_field="approved",
            label_field="claim_text"),
        _action(
            "open_safety_signal", "Open a safety signal", "safety_signal",
            "Open a pharmacovigilance safety signal for investigation.",
            ["pharmacovigilance", "medical"],
            {"status": "Open"},
            [
                _rule("deny", "status == 'Open'",
                      "Signal is already open"),
                _rule("approval", "severity == 'High' or severity == 'Critical'",
                      "High-severity signals need medical acknowledgement",
                      role="medical"),
            ],
            id_field="signal_id", status_field="status",
            label_field="signal_name"),
        _action(
            "close_deviation", "Close a deviation", "deviation",
            "Close a manufacturing or quality deviation after CAPA.",
            ["quality"],
            {"status": "Closed"},
            [
                _rule("deny", "status == 'Closed'",
                      "Deviation is already closed"),
                _rule("approval", "severity == 'Major' or severity == 'Critical'",
                      "Major deviations need regulatory acknowledgement",
                      role="regulatory"),
            ],
            id_field="deviation_id", status_field="status"),
        _action(
            "approve_market_access", "Approve market-access dossier", "product",
            "Approve a product for market-access submission.",
            ["market_access", "regulatory"],
            {"launch_status": "Launched"},
            [
                _rule("deny", "launch_status == 'Launched'",
                      "Product is already launched"),
                _rule("deny", "launch_status == 'Discontinued'",
                      "Discontinued products cannot launch"),
                _rule("approval", "launch_status == 'In Development'",
                      "In-development products need regulatory approval",
                      role="regulatory"),
            ],
            id_field="product_id", status_field="launch_status",
            label_field="product_name"),
        _action(
            "release_clinical_supply", "Release clinical supply",
            "production_order",
            "Release a clinical-supply production order.",
            ["supply", "quality"],
            {"status": "Released"},
            [
                _rule("deny", "status == 'Released' or status == 'Completed'",
                      "Order is already released or completed"),
                _rule("deny", "status == 'Cancelled'",
                      "Cancelled orders cannot be released"),
                _rule("approval", "quantity > 10000",
                      "Large clinical-supply releases need quality co-sign",
                      role="quality"),
            ],
            id_field="production_order_id", status_field="status"),
    ]


def _retail_actions() -> list[dict]:
    return [
        _action(
            "approve_assortment", "Approve assortment", "assortment",
            "Approve a category assortment for the next season.",
            ["category_manager", "buyer"],
            {"status": "Approved"},
            [
                _rule("deny", "status == 'Approved'",
                      "Assortment is already approved"),
                _rule("approval", "status == 'Draft'",
                      "Draft assortments need buyer co-sign",
                      role="buyer"),
            ],
            id_field="assortment_id", status_field="status",
            label_field="assortment_name"),
        _action(
            "release_promotion", "Release a promotion", "promotion",
            "Release a promotion to stores.",
            ["merchandiser", "category_manager"],
            {"status": "Live"},
            [
                _rule("deny", "status == 'Live' or status == 'Ended'",
                      "Promotion is already live or ended"),
                _rule("approval", "discount_pct > 30",
                      "Deep discounts need finance approval",
                      role="finance",
                      policy="Promotions above 30% discount require finance sign-off."),
            ],
            id_field="promotion_id", status_field="status",
            label_field="promotion_name"),
        _action(
            "approve_markdown", "Approve a markdown", "markdown",
            "Approve a permanent or seasonal markdown.",
            ["merchandiser", "finance"],
            {"status": "Approved"},
            [
                _rule("deny", "status == 'Approved'",
                      "Markdown is already approved"),
                _rule("approval", "discount_pct > 40",
                      "Steep markdowns need finance approval",
                      role="finance"),
            ],
            id_field="markdown_id", status_field="status"),
        _action(
            "place_purchase_order", "Place a purchase order", "purchase_order",
            "Place a purchase order with a vendor.",
            ["buyer", "logistics"],
            {"status": "Placed"},
            [
                _rule("deny", "status == 'Placed' or status == 'Received'",
                      "Order is already placed or received"),
                _rule("approval", "amount > 100000",
                      "Large POs need category manager approval",
                      role="category_manager"),
            ],
            id_field="po_id", status_field="status",
            label_field="po_number"),
        _action(
            "approve_return", "Approve a return", "return",
            "Approve a customer or store return.",
            ["store_ops", "finance"],
            {"status": "Approved"},
            [
                _rule("deny", "status == 'Approved' or status == 'Refunded'",
                      "Return is already approved"),
                _rule("approval", "amount > 500",
                      "High-value returns need finance approval",
                      role="finance"),
            ],
            id_field="return_id", status_field="status"),
        _action(
            "release_product", "Release a product to range", "product",
            "Release a product into the active selling range.",
            ["category_manager", "buyer"],
            {"launch_status": "Launched"},
            [
                _rule("deny", "launch_status == 'Launched'",
                      "Product is already in range"),
                _rule("deny", "launch_status == 'Discontinued'",
                      "Discontinued products cannot re-enter without a new SKU"),
                _rule("approval", "launch_status == 'Concept' or launch_status == 'In Development'",
                      "Pre-launch products need buyer approval",
                      role="buyer"),
            ],
            id_field="product_id", status_field="launch_status",
            label_field="product_name"),
        _action(
            "hold_inventory_batch", "Hold an inventory batch", "batch",
            "Place an inventory / fulfilment batch on hold.",
            ["logistics", "store_ops"],
            {"disposition": "On Hold"},
            [
                _rule("deny", "disposition == 'On Hold'",
                      "Batch is already on hold"),
            ],
            id_field="batch_id", status_field="disposition"),
        _action(
            "cancel_purchase_order", "Cancel a purchase order",
            "purchase_order",
            "Cancel an open purchase order.",
            ["buyer", "logistics"],
            {"status": "Cancelled"},
            [
                _rule("deny", "status == 'Cancelled'",
                      "Order is already cancelled"),
                _rule("deny", "status == 'Received'",
                      "Received orders cannot be cancelled"),
                _rule("approval", "status == 'Placed'",
                      "Placed orders need logistics cancel approval",
                      role="logistics"),
            ],
            id_field="po_id", status_field="status",
            label_field="po_number"),
    ]


CATALOGUE: dict[str, list[dict]] = {
    "cpg": _cpg_actions(),
    "pharma": _pharma_actions(),
    "retail": _retail_actions(),
}


def canonical_industry(name: str | None) -> str | None:
    if not name:
        return None
    key = _norm(name).replace(" ", "_")
    if key in ("cpg_personal_care", "fmcg", "cpg_fmcg"):
        return "cpg"
    if key in INDUSTRIES:
        return key
    if key.startswith("cpg"):
        return "cpg"
    if key.startswith("pharma") or "life science" in _norm(name):
        return "pharma"
    if key.startswith("retail"):
        return "retail"
    return None


def catalogue(industry: str) -> list[dict]:
    key = canonical_industry(industry)
    if key not in CATALOGUE:
        raise ActionError(f"unknown industry {industry!r}; use cpg, pharma or retail")
    return [dict(a) for a in CATALOGUE[key]]


def get_action(industry: str, action_id: str) -> dict:
    for action in catalogue(industry):
        if action["id"] == action_id:
            return action
    raise ActionError(f"unknown action {action_id!r} for {industry}")


def roles_for(industry: str) -> dict:
    key = canonical_industry(industry) or industry
    if key not in ROLES:
        raise ActionError(f"unknown industry {industry!r}")
    return {"industry": key, "roles": ROLES[key], "people": PEOPLE[key]}


# -- rule evaluation ---------------------------------------------------------- #

_CMP = re.compile(
    r"""(?P<field>[A-Za-z_][\w]*)\s*
        (?P<op>==|!=|>=|<=|>|<)\s*
        (?:'(?P<sval>[^']*)'|(?P<nval>-?\d+(?:\.\d+)?)|(?P<empty>''))
    """,
    re.VERBOSE,
)


def _cmp(record: dict, field: str, op: str, raw: Any) -> bool:
    left = record.get(field)
    if left is None:
        left = ""
    right = "" if raw is None else raw
    if op in ("==", "!="):
        equal = str(left) == str(right)
        return equal if op == "==" else not equal
    try:
        ln, rn = float(left), float(right)
    except (TypeError, ValueError):
        return False
    if op == ">":
        return ln > rn
    if op == ">=":
        return ln >= rn
    if op == "<":
        return ln < rn
    if op == "<=":
        return ln <= rn
    return False


def _eval_clause(record: dict, clause: str) -> bool:
    clause = (clause or "").strip()
    if not clause:
        return True
    # split on ' or ' / ' and ' at top level (simple, no nesting)
    if " or " in clause:
        return any(_eval_clause(record, p) for p in clause.split(" or "))
    if " and " in clause:
        return all(_eval_clause(record, p) for p in clause.split(" and "))
    m = _CMP.fullmatch(clause.strip())
    if not m:
        return False
    if m.group("empty") is not None:
        raw: Any = ""
    elif m.group("sval") is not None:
        raw = m.group("sval")
    else:
        raw = float(m.group("nval")) if "." in (m.group("nval") or "") \
            else int(m.group("nval"))
    return _cmp(record, m.group("field"), m.group("op"), raw)


def evaluate_rules(action: dict, record: dict) -> dict:
    """Return outcome + rule trace for an action against one record."""
    trace = []
    deny = None
    approval = None
    for rule in action.get("rules") or []:
        fired = _eval_clause(record, rule.get("when", ""))
        entry = {
            "effect": rule["effect"],
            "when": rule.get("when", ""),
            "message": rule.get("message", ""),
            "role": rule.get("role") or "",
            "policy": rule.get("policy") or "",
            "fired": fired,
        }
        trace.append(entry)
        if not fired:
            continue
        if rule["effect"] == "deny" and deny is None:
            deny = entry
        elif rule["effect"] == "approval" and approval is None:
            approval = entry
    if deny:
        return {"outcome": "denied", "message": deny["message"],
                "needed_role": "", "trace": trace, "set": action.get("set") or {}}
    if approval:
        return {"outcome": "needs_approval", "message": approval["message"],
                "needed_role": approval.get("role") or "",
                "trace": trace, "set": action.get("set") or {}}
    return {"outcome": "allowed", "message": "Rules passed.",
            "needed_role": "", "trace": trace, "set": action.get("set") or {}}


# -- bind action entity → ontology table -------------------------------------- #

def _match_thing(view: dict, entity: str) -> dict | None:
    aliases = _ENTITY_ALIASES.get(entity, (entity,))
    wanted = {_norm(a) for a in aliases}
    best, best_score = None, -1
    for thing in view.get("things") or []:
        name = _norm(thing.get("name") or "")
        key = _norm(thing.get("key") or "")
        score = 0
        if name in wanted or key in wanted:
            score = 100
        else:
            words = set(name.split())
            if any(a in words for a in wanted):
                # Fewer extra words beat compound near-misses
                # ("formula" → Product Formula over Formula Ingredient).
                score = 40 - len(words)
        for member in thing.get("tables") or []:
            table = _norm(member.split(".")[-1])
            if table in wanted:
                score = max(score, 90)
            elif any(table.endswith(" " + a) or table.startswith(a + " ")
                     for a in wanted):
                score = max(score, 20)
        if score > best_score:
            best, best_score = thing, score
    return best if best_score > 0 else None


def _resolve_table(layer, view: dict, entity: str) -> dict | None:
    thing = _match_thing(view, entity)
    if not thing:
        return None
    for member in thing.get("tables") or []:
        if "#" in member:
            continue
        source, _, table = member.partition(".")
        try:
            schema = layer._bundle(source).schema
        except KeyError:
            continue
        ref = table_ref(layer.graph, schema, table, source=source)
        cols = [f["column"] for f in thing.get("fields") or [] if f.get("table") == member]
        if not cols:
            # fall back to DESCRIBE
            bare = ref.strip('"')
            try:
                cols = [r[0] for r in layer.graph.sql(f'DESCRIBE "{bare}"')]
            except Exception:  # noqa: BLE001
                cols = []
        return {
            "thing": thing["name"],
            "member": member,
            "sql_name": ref,
            "columns": cols,
            "fields": [f for f in thing.get("fields") or [] if f.get("table") == member],
        }
    return None


def _pick_id_field(action: dict, binding: dict | None) -> str:
    if action.get("id_field"):
        preferred = action["id_field"]
        if binding and preferred in binding["columns"]:
            return preferred
        if binding is None:
            return preferred
    if not binding:
        return action.get("id_field") or "id"
    cols = binding["columns"]
    for c in cols:
        if c.endswith("_id") or c == "id":
            return c
    return cols[0] if cols else "id"


def _pick_label_field(action: dict, binding: dict | None, id_field: str) -> str:
    if action.get("label_field") and binding \
            and action["label_field"] in binding["columns"]:
        return action["label_field"]
    if not binding:
        return action.get("label_field") or id_field
    for c in ("name", "code", "title", "text"):
        for col in binding["columns"]:
            if col == c or col.endswith(f"_{c}"):
                return col
    return id_field


def _qi(name: str) -> str:
    return name if name.startswith('"') else f'"{name}"'


def _row_to_dict(columns: list[str], row: tuple) -> dict:
    out = {}
    for c, v in zip(columns, row):
        if v is None:
            out[c] = ""
        elif isinstance(v, (int, float, bool)):
            out[c] = v
        else:
            out[c] = str(v)
    return out


def _enrich_batch_qc(layer, view: dict, record: dict) -> None:
    """Attach quality_check.result as qc_result for batch release rules."""
    ref = None
    for thing in view.get("things") or []:
        for member in thing.get("tables") or []:
            table = member.split(".")[-1].lower()
            if table == "quality_check":
                source, _, raw = member.partition(".")
                try:
                    schema = layer._bundle(source).schema
                except KeyError:
                    continue
                ref = table_ref(layer.graph, schema, raw, source=source)
                break
        if ref:
            break
    if not ref:
        record.setdefault("qc_result", "")
        return
    batch_id = str(record.get("batch_id") or record.get(record.get("__id_field", ""), ""))
    try:
        _cols, rows = layer.graph.query_with_columns(
            f"SELECT result FROM {ref} "
            f"WHERE CAST(batch_id AS VARCHAR) = ? "
            f"ORDER BY CASE WHEN lower(CAST(result AS VARCHAR)) = 'fail' THEN 0 ELSE 1 END "
            f"LIMIT 1",
            [batch_id])
        record["qc_result"] = str(rows[0][0]) if rows else ""
    except Exception:  # noqa: BLE001
        record["qc_result"] = ""


def load_record(layer, view: dict, action: dict, record_id: str) -> dict:
    binding = _resolve_table(layer, view, action["entity"])
    if not binding:
        raise ActionError(
            f"this ontology has no {action['entity']} table; "
            f"connect data that includes {action['entity']} to run this action")
    id_field = _pick_id_field(action, binding)
    ref = binding["sql_name"]
    cols, rows = layer.graph.query_with_columns(
        f"SELECT * FROM {ref} WHERE CAST({_qi(id_field)} AS VARCHAR) = ? LIMIT 1",
        [str(record_id)])
    if not rows:
        raise ActionError(f"no {action['entity']} with id {record_id!r}")
    record = _row_to_dict(cols, rows[0])
    record["__id_field"] = id_field
    record["__sql_name"] = ref
    record["__label_field"] = _pick_label_field(action, binding, id_field)
    if action["entity"] == "batch":
        _enrich_batch_qc(layer, view, record)
    return record


def list_options(layer, view: dict, action: dict, limit: int = 200) -> dict:
    binding = _resolve_table(layer, view, action["entity"])
    if not binding:
        return {"entity": action["entity"], "bound": False, "options": [],
                "message": f"No {action['entity']} table in this ontology."}
    id_field = _pick_id_field(action, binding)
    label_field = _pick_label_field(action, binding, id_field)
    status_field = action.get("status_field") or ""
    ref = binding["sql_name"]
    select = [id_field]
    if label_field != id_field and label_field in binding["columns"]:
        select.append(label_field)
    if status_field and status_field in binding["columns"] and status_field not in select:
        select.append(status_field)
    cols_sql = ", ".join(_qi(c) for c in select)
    try:
        cols, rows = layer.graph.query_with_columns(
            f"SELECT {cols_sql} FROM {ref} ORDER BY {_qi(id_field)} LIMIT ?",
            [int(limit)])
    except Exception as exc:  # noqa: BLE001
        return {"entity": action["entity"], "bound": True, "options": [],
                "message": str(exc)}
    options = []
    for row in rows:
        data = _row_to_dict(cols, row)
        rid = str(data.get(id_field, ""))
        label = str(data.get(label_field) or rid)
        status = str(data.get(status_field, "")) if status_field else ""
        options.append({"id": rid, "label": label, "status": status})
    return {"entity": action["entity"], "bound": True, "thing": binding["thing"],
            "id_field": id_field, "label_field": label_field,
            "status_field": status_field, "options": options, "message": ""}


def _apply_update(graph, record: dict, set_fields: dict) -> None:
    ref = record["__sql_name"]
    id_field = record["__id_field"]
    rid = record[id_field]
    if not set_fields:
        return
    assigns = ", ".join(f"{_qi(k)} = ?" for k in set_fields)
    values = list(set_fields.values()) + [str(rid)]
    with graph.lock:
        graph.con.execute(
            f"UPDATE {ref} SET {assigns} WHERE CAST({_qi(id_field)} AS VARCHAR) = ?",
            values)


# -- audit / approvals persistence -------------------------------------------- #

def _audit(graph, ontology_id: str, industry: str, action_id: str,
           record_id: str, outcome: str, by_user: str, by_role: str,
           detail: dict | None = None) -> None:
    ensure_schema(graph)
    with graph.lock:
        graph.con.execute(
            "INSERT INTO act_audit (id, ontology_id, industry, action_id, record_id,"
            " outcome, by_user, by_role, detail, at_ts) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [uuid.uuid4().hex, ontology_id, industry, action_id, record_id,
             outcome, by_user, by_role, json.dumps(detail or {}), _now()])


def list_audit(graph, ontology_id: str, limit: int = 100) -> list[dict]:
    ensure_schema(graph)
    rows = graph.sql(
        "SELECT id, ontology_id, industry, action_id, record_id, outcome,"
        " by_user, by_role, detail, at_ts FROM act_audit"
        " WHERE ontology_id = ? ORDER BY at_ts DESC LIMIT ?",
        [ontology_id, int(limit)])
    out = []
    for r in rows:
        detail = {}
        try:
            detail = json.loads(r[8] or "{}")
        except json.JSONDecodeError:
            detail = {"raw": r[8]}
        out.append({
            "id": r[0], "ontology_id": r[1], "industry": r[2], "action_id": r[3],
            "record_id": r[4], "outcome": r[5], "by": r[6], "role": r[7],
            "detail": detail, "at": r[9],
        })
    return out


def _queue_approval(graph, ontology_id: str, industry: str, action: dict,
                    record: dict, verdict: dict, by_user: str,
                    by_role: str) -> dict:
    ensure_schema(graph)
    id_field = record["__id_field"]
    label_field = record.get("__label_field") or id_field
    rid = str(record[id_field])
    label = str(record.get(label_field) or rid)
    aid = uuid.uuid4().hex
    clean = {k: v for k, v in record.items() if not str(k).startswith("__")}
    with graph.lock:
        graph.con.execute(
            "INSERT INTO act_approvals (id, ontology_id, industry, action_id,"
            " record_id, record_label, payload, set_fields, needed_role,"
            " requested_by, requested_by_role, status, decided_by, decided_at,"
            " note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [aid, ontology_id, industry, action["id"], rid, label,
             json.dumps(clean), json.dumps(verdict.get("set") or action.get("set") or {}),
             verdict.get("needed_role") or "", by_user, by_role, "pending",
             "", "", "", _now()])
    return {
        "id": aid, "action_id": action["id"], "action_label": action["label"],
        "record_id": rid, "record_label": label,
        "needed_role": verdict.get("needed_role") or "",
        "requested_by": by_user, "requested_by_role": by_role,
        "status": "pending", "message": verdict.get("message") or "",
    }


def list_approvals(graph, ontology_id: str, role: str | None = None,
                   mine: str | None = None) -> dict:
    ensure_schema(graph)
    rows = graph.sql(
        "SELECT id, ontology_id, industry, action_id, record_id, record_label,"
        " payload, set_fields, needed_role, requested_by, requested_by_role,"
        " status, decided_by, decided_at, note, created_at"
        " FROM act_approvals WHERE ontology_id = ? ORDER BY created_at DESC",
        [ontology_id])
    waiting, mine_rows, decided = [], [], []
    for r in rows:
        item = {
            "id": r[0], "ontology_id": r[1], "industry": r[2], "action_id": r[3],
            "record_id": r[4], "record_label": r[5],
            "needed_role": r[8], "requested_by": r[9], "requested_by_role": r[10],
            "status": r[11], "decided_by": r[12], "decided_at": r[13],
            "note": r[14], "created_at": r[15],
            "action_label": next(
                (a["label"] for a in CATALOGUE.get(r[2], []) if a["id"] == r[3]),
                r[3]),
        }
        if item["status"] == "pending":
            if role and item["needed_role"] == role and item["requested_by"] != (mine or ""):
                waiting.append(item)
            if mine and item["requested_by"] == mine:
                mine_rows.append(item)
            elif not mine and not role:
                waiting.append(item)
        else:
            decided.append(item)
    return {"waiting": waiting, "mine": mine_rows, "decided": decided[:50]}


# -- public run / dry-run / decide -------------------------------------------- #

def _person(industry: str, person_id: str) -> dict:
    for p in PEOPLE.get(canonical_industry(industry) or industry, []):
        if p["id"] == person_id:
            return p
    raise ActionError(f"unknown person {person_id!r} for {industry}")


def dry_run(layer, view: dict, ontology_id: str, industry: str,
            action_id: str, record_id: str, person_id: str) -> dict:
    industry = canonical_industry(industry) or industry
    action = get_action(industry, action_id)
    person = _person(industry, person_id)
    record = load_record(layer, view, action, record_id)
    verdict = evaluate_rules(action, record)
    runner_ok = person["role"] in (action.get("runners") or [])
    clean = {k: v for k, v in record.items() if not str(k).startswith("__")}
    result = {
        "mode": "dry_run",
        "industry": industry,
        "action": {"id": action["id"], "label": action["label"],
                   "entity": action["entity"], "runners": action["runners"],
                   "rules": action["rules"], "set": action.get("set") or {}},
        "person": person,
        "record": clean,
        "record_id": str(record[record["__id_field"]]),
        "runner_ok": runner_ok,
        **verdict,
    }
    if not runner_ok and verdict["outcome"] == "allowed":
        result["outcome"] = "denied"
        result["message"] = (
            f"{person['name']} ({person['role']}) cannot run this action. "
            f"Allowed roles: {', '.join(action['runners'])}.")
        result["trace"] = list(verdict["trace"]) + [{
            "effect": "deny", "when": "runner role",
            "message": result["message"], "role": "", "policy": "", "fired": True,
        }]
    _audit(layer.graph, ontology_id, industry, action_id,
           result["record_id"], f"dry_run:{result['outcome']}",
           person["id"], person["role"],
           {"message": result["message"]})
    return result


def run(layer, view: dict, ontology_id: str, industry: str,
        action_id: str, record_id: str, person_id: str) -> dict:
    industry = canonical_industry(industry) or industry
    action = get_action(industry, action_id)
    person = _person(industry, person_id)
    if person["role"] not in (action.get("runners") or []):
        raise ActionError(
            f"{person['name']} ({person['role']}) cannot run {action['label']}. "
            f"Allowed: {', '.join(action['runners'])}.")
    record = load_record(layer, view, action, record_id)
    verdict = evaluate_rules(action, record)
    clean = {k: v for k, v in record.items() if not str(k).startswith("__")}
    base = {
        "mode": "run",
        "industry": industry,
        "action": {"id": action["id"], "label": action["label"],
                   "entity": action["entity"], "runners": action["runners"],
                   "rules": action["rules"], "set": action.get("set") or {}},
        "person": person,
        "record": clean,
        "record_id": str(record[record["__id_field"]]),
        "runner_ok": True,
        **verdict,
    }
    if verdict["outcome"] == "denied":
        _audit(layer.graph, ontology_id, industry, action_id,
               base["record_id"], "denied", person["id"], person["role"],
               {"message": verdict["message"]})
        return base
    if verdict["outcome"] == "needs_approval":
        queued = _queue_approval(
            layer.graph, ontology_id, industry, action, record, verdict,
            person["id"], person["role"])
        _audit(layer.graph, ontology_id, industry, action_id,
               base["record_id"], "needs_approval", person["id"], person["role"],
               {"message": verdict["message"], "approval_id": queued["id"],
                "needed_role": queued["needed_role"]})
        return {**base, "approval": queued}
    # apply
    _apply_update(layer.graph, record, verdict.get("set") or action.get("set") or {})
    updated = {**clean, **(verdict.get("set") or {})}
    _audit(layer.graph, ontology_id, industry, action_id,
           base["record_id"], "applied", person["id"], person["role"],
           {"message": "Applied.", "set": verdict.get("set") or {}})
    return {**base, "outcome": "applied", "message": "Applied.",
            "record": updated}


def decide_approval(layer, view: dict, ontology_id: str, approval_id: str,
                    person_id: str, decision: str, note: str = "") -> dict:
    ensure_schema(layer.graph)
    decision = (decision or "").strip().lower()
    if decision not in ("approve", "reject"):
        raise ActionError("decision must be 'approve' or 'reject'")
    rows = layer.graph.sql(
        "SELECT id, ontology_id, industry, action_id, record_id, record_label,"
        " payload, set_fields, needed_role, requested_by, requested_by_role,"
        " status FROM act_approvals WHERE id = ? AND ontology_id = ?",
        [approval_id, ontology_id])
    if not rows:
        raise ActionError(f"no approval {approval_id!r}")
    r = rows[0]
    if r[11] != "pending":
        raise ActionError(f"approval already {r[11]}")
    industry = r[2]
    person = _person(industry, person_id)
    if person["id"] == r[9]:
        raise ActionError("you cannot approve your own request")
    if person["role"] != r[8]:
        raise ActionError(
            f"this request waits for {r[8]}; {person['name']} is {person['role']}")
    action = get_action(industry, r[3])
    if decision == "reject":
        with layer.graph.lock:
            layer.graph.con.execute(
                "UPDATE act_approvals SET status=?, decided_by=?, decided_at=?, note=? "
                "WHERE id=?",
                ["rejected", person["id"], _now(), note, approval_id])
        _audit(layer.graph, ontology_id, industry, action["id"], r[4],
               "approval_rejected", person["id"], person["role"],
               {"approval_id": approval_id, "note": note})
        return {"id": approval_id, "status": "rejected", "by": person}
    # re-check rules on the live record, then apply
    record = load_record(layer, view, action, r[4])
    verdict = evaluate_rules(action, record)
    if verdict["outcome"] == "denied":
        with layer.graph.lock:
            layer.graph.con.execute(
                "UPDATE act_approvals SET status=?, decided_by=?, decided_at=?, note=? "
                "WHERE id=?",
                ["blocked", person["id"], _now(),
                 verdict["message"], approval_id])
        _audit(layer.graph, ontology_id, industry, action["id"], r[4],
               "approval_blocked", person["id"], person["role"],
               {"approval_id": approval_id, "message": verdict["message"]})
        return {"id": approval_id, "status": "blocked",
                "message": verdict["message"], "by": person}
    set_fields = json.loads(r[7] or "{}") or (verdict.get("set") or {})
    _apply_update(layer.graph, record, set_fields)
    with layer.graph.lock:
        layer.graph.con.execute(
            "UPDATE act_approvals SET status=?, decided_by=?, decided_at=?, note=? "
            "WHERE id=?",
            ["approved", person["id"], _now(), note, approval_id])
    _audit(layer.graph, ontology_id, industry, action["id"], r[4],
           "approval_applied", person["id"], person["role"],
           {"approval_id": approval_id, "set": set_fields, "note": note})
    return {"id": approval_id, "status": "approved", "by": person,
            "set": set_fields, "record_id": r[4]}


def listing(layer, view: dict, industry: str) -> dict:
    industry = canonical_industry(industry) or industry
    actions = catalogue(industry)
    bound = []
    for action in actions:
        binding = _resolve_table(layer, view, action["entity"])
        bound.append({
            **action,
            "bound": binding is not None,
            "thing": binding["thing"] if binding else None,
        })
    return {
        "industry": industry,
        "roles": ROLES[industry],
        "people": PEOPLE[industry],
        "actions": bound,
        "intro": ("The only way to change operational records. Every action is "
                  "checked against its rules; a dry run shows which would fire "
                  "without changing anything."),
    }
