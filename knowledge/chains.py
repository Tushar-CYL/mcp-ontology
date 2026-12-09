"""Industry value chains the product ships as Domain and Process.

Domain is the board: stages across, sub-domains underneath. Process is the
same stages in order. A team edits the seeded copy; the lists here are the
platform reference. Keys are ``cpg``, ``pharma`` and ``retail``. ``None`` on
connect means no chain is applied.

CPG follows the manager's eight towers and nineteen domains. Pharma and
Retail follow the value-chain boards supplied with that note. The personal-care
entities (Brand, Formula, Batch, and the rest) sit on the CPG chain so a
connected CPG file still matches the industry terms.
"""

from __future__ import annotations

INDUSTRIES = ("cpg", "pharma", "retail")

# Personal-care entities already used to recognise a connected CPG file.
# stage is the tower they belong on.
_CPG_ENTITIES = [
    ("brand", "Brand", "market", ["brand name", "label"],
     "A named range of products a company markets under one identity.",
     []),
    ("category", "Category", "understand", ["product category", "segment", "class"],
     "A grouping of products that serve a similar consumer need.",
     []),
    ("product", "Product", "innovate", ["sku", "finished good", "item"],
     "A sellable finished consumer good, belonging to a brand and a category.",
     [("belongs_to", "cpg.entity.brand"), ("classified_as", "cpg.entity.category")]),
    ("formula", "Formula", "innovate", ["formulation", "recipe", "bill of materials"],
     "The approved, versioned recipe for a product.",
     [("belongs_to", "cpg.entity.product"), ("contains", "cpg.entity.ingredient")]),
    ("ingredient", "Ingredient", "innovate", ["inci", "component", "constituent"],
     "A substance used in a formula, declared by its INCI or common name.",
     [("derived_from", "cpg.entity.raw_material")]),
    ("formula_ingredient", "Formula Ingredient", "innovate", ["recipe line", "ingredient usage"],
     "One ingredient's inclusion in a formula, with its percentage.",
     [("part_of", "cpg.entity.formula"), ("uses", "cpg.entity.ingredient")]),
    ("raw_material", "Raw Material", "source", ["material", "input material"],
     "A purchased material supplied by a vendor.",
     [("sourced_from", "cpg.entity.supplier")]),
    ("supplier", "Supplier", "source", ["vendor", "trading partner"],
     "An external organisation that supplies materials, with a risk rating.",
     []),
    ("specification", "Specification", "plan", ["spec", "quality specification"],
     "An approved target or limit a product must meet.",
     [("constrains", "cpg.entity.product")]),
    ("trial", "Trial", "innovate", ["experiment", "lab trial", "stability study"],
     "A test run on a formula that records an outcome.",
     [("evaluates", "cpg.entity.formula")]),
    ("trial_result", "Trial Result", "innovate", ["test result", "measurement"],
     "A single measured value from a trial, with its pass or fail judgement.",
     [("measured_in", "cpg.entity.trial")]),
    ("packaging_component", "Packaging Component", "innovate", ["pack component", "primary pack"],
     "A physical part of a product's packaging, such as a bottle, cap or carton.",
     [("packs", "cpg.entity.product")]),
    ("claim", "Claim", "innovate", ["product claim", "label claim"],
     "A stated benefit of a product, with an approval status.",
     [("made_about", "cpg.entity.product")]),
    ("plant", "Plant", "plan", ["factory", "manufacturing site"],
     "A manufacturing site where products are made.",
     []),
    ("production_order", "Production Order", "plan", ["work order", "manufacturing order"],
     "An instruction to make a quantity of a product at a plant.",
     [("produces", "cpg.entity.product"), ("runs_at", "cpg.entity.plant")]),
    ("batch", "Batch", "plan", ["lot", "production batch"],
     "A quantity of product made in one run, with a disposition such as released or rejected.",
     [("fulfils", "cpg.entity.production_order"), ("made_to", "cpg.entity.formula")]),
    ("quality_check", "Quality Check", "plan", ["quality control", "qc", "inspection"],
     "A quality test on a batch against a specification.",
     [("checks", "cpg.entity.batch")]),
]


def _cpg():
    return {
        "key": "cpg",
        "domain": "CPG",
        "subdomain": "CPG / FMCG",
        "description": "CPG value chain, from consumer insight to loyalty. Embedded industry knowledge a team can edit.",
        "stages": [
            ("understand", "Understand Consumer & Market",
             "Understand people, markets and opportunities.", [
                 ("consumer_intelligence", "Consumer & Market Intelligence",
                  ["Consumer Insights", "Market Research", "Trends & Foresight", "Social Listening",
                   "Competitive Intelligence", "Category Insights", "Shopper Insights",
                   "Consumer Segmentation", "Pricing / Willingness-to-Pay Research"]),
             ]),
            ("innovate", "Innovate & Develop",
             "Create products people love, and keep them safe.", [
                 ("innovation", "Innovation, R&D & Product Development",
                  ["Idea / Concept Management", "Product / Formulation Development",
                   "Ingredient & Material Research", "Sensory Science", "Consumer Testing",
                   "Packaging R&D", "Claims Development", "Product Testing", "Pilot / Scale-up",
                   "Product Lifecycle Management"]),
                 ("regulatory", "Regulatory, Quality & Product Safety",
                  ["Regulatory Affairs", "Product Compliance", "Label & Claims Compliance",
                   "Food / Product Safety", "Quality Management", "Specifications Management",
                   "Laboratory / LIMS", "Traceability", "Audit Management", "Recall Management"]),
             ]),
            ("source", "Source",
             "Secure the right materials from suppliers the company trusts.", [
                 ("sourcing", "Strategic Sourcing & Procurement",
                  ["Supplier Discovery", "Supplier Qualification", "Raw Material Sourcing",
                   "Packaging Procurement", "Contract Management", "Supplier Risk",
                   "Commodity Management", "Procurement Analytics", "Sustainable Sourcing"]),
             ]),
            ("plan", "Plan & Make",
             "Balance demand and supply, then make the product.", [
                 ("planning", "Supply & Demand Planning",
                  ["Demand Forecasting", "S&OP / IBP", "Supply Planning", "Inventory Planning",
                   "Production Planning", "Material Requirements Planning", "Capacity Planning",
                   "Scenario Planning", "New Product Forecasting"]),
                 ("make", "Manufacturing / Make",
                  ["Production Scheduling", "Plant Operations", "Batch / Recipe Management", "OEE",
                   "Process Optimization", "Manufacturing Quality", "Yield / Loss Optimization",
                   "Waste Reduction", "Predictive Maintenance", "Energy Management"]),
             ]),
            ("move", "Move & Fulfil",
             "Move products reliably from the factory to the shelf.", [
                 ("logistics", "Supply Chain & Logistics",
                  ["Warehouse Management", "Transportation", "Distribution", "Network Planning",
                   "Route Optimization", "Inventory Optimization", "Cold Chain", "Control Tower",
                   "Track & Trace", "Logistics Cost Optimization"]),
             ]),
            ("market", "Market & Sell",
             "Create demand and sell through the channels that reach the shopper.", [
                 ("sales", "Commercial / Sales",
                  ["Sales Planning", "Key Account Management", "Territory Management", "Field Sales",
                   "Sales Forecasting", "Distributor Management", "Sales Force Effectiveness"]),
                 ("rgm", "Revenue Growth Management",
                  ["Pricing", "Price-Pack Architecture", "Promotions", "Trade Spend",
                   "Trade Promotion Management", "Assortment", "Price Elasticity",
                   "Promotion Effectiveness"]),
                 ("brand", "Marketing & Brand Management",
                  ["Brand Strategy", "Campaign Planning", "Media Planning", "Content",
                   "Digital Marketing", "Marketing Mix Modeling", "Brand Health", "Marketing ROI"]),
                 ("trade", "Trade / Channel Management",
                  ["Modern Trade", "General Trade", "Distributor Management", "Retail Execution",
                   "Merchandising", "On-shelf Availability", "Planogram Compliance", "Trade Claims"]),
                 ("ecommerce", "E-commerce & Digital Commerce",
                  ["D2C", "Marketplace Management", "Digital Shelf", "Product Content",
                   "Search & Discoverability", "Retail Media", "Ratings & Reviews", "Omnichannel"]),
             ]),
            ("serve", "Serve & Retain",
             "Look after the shopper and the retailer after the sale.", [
                 ("customer", "Customer / Retailer Management",
                  ["Customer 360", "Account Profitability", "Joint Business Planning",
                   "Order Management", "Customer Service", "OTIF", "Customer Claims", "Deductions"]),
                 ("engagement", "Consumer Engagement & Experience",
                  ["Consumer 360", "CRM / Loyalty", "Contact Center", "Consumer Care",
                   "Personalization", "Complaints", "Product Feedback", "Sentiment", "Next Best Action"]),
                 ("returns", "Returns, Reverse Logistics & Recovery",
                  ["Returns", "Damaged / Expired Goods", "Recall Logistics", "Reverse Distribution",
                   "Claims Validation", "Chargebacks", "Dispute Resolution", "Recovery", "Recycling"]),
             ]),
            ("run", "Run the Enterprise",
             "The functions that run across the whole chain.", [
                 ("finance", "Finance & Enterprise Performance",
                  ["FP&A", "Product / Brand P&L", "Cost-to-Serve", "Margin Analytics",
                   "Working Capital", "Order-to-Cash", "Procure-to-Pay", "Financial Close"]),
                 ("esg", "Sustainability & ESG",
                  ["Carbon Accounting", "Scope 1/2/3", "Sustainable Packaging", "Waste",
                   "Responsible Sourcing", "Supplier ESG", "Circular Economy", "ESG Reporting"]),
                 ("data", "Enterprise Data, Analytics & AI",
                  ["Data Governance", "MDM", "Data Quality", "Metadata", "Knowledge Graph / Ontology",
                   "BI & Analytics", "Data Science", "GenAI", "Decision Intelligence"]),
                 ("corporate", "Corporate / Enterprise Functions",
                  ["HR & Workforce", "Legal", "Risk", "IT", "Cybersecurity",
                   "Shared Services", "Knowledge Management"]),
             ]),
        ],
    }


def _pharma():
    return {
        "key": "pharma",
        "domain": "Pharma",
        "subdomain": "Pharma / Life Sciences",
        "description": "Life-sciences value chain, from discovery to post-market. Embedded industry knowledge a team can edit.",
        "stages": [
            ("discover", "Research & Early Discovery",
             "Turn scientific insight into promising assets.", [
                 ("target_id", "Target Identification", []),
                 ("target_val", "Target Validation", []),
                 ("screening", "Hit Identification & Screening", []),
                 ("structural", "Structural Biology", []),
                 ("computational", "Computational Drug Discovery", []),
                 ("aiml", "AI/ML for Discovery", []),
                 ("translational", "Translational Research", []),
                 ("biomarker", "Biomarker Research", []),
                 ("alliances", "External Innovation / Alliances", []),
             ]),
            ("develop", "Preclinical & Clinical Development",
             "Develop safe and effective therapies.", [
                 ("preclinical", "Preclinical Research", []),
                 ("tox", "Toxicology & Safety", []),
                 ("trial_design", "Clinical Trial Design", []),
                 ("recruitment", "Patient Recruitment", []),
                 ("sites", "Site Management", []),
                 ("clin_ops", "Clinical Operations", []),
                 ("biostats", "Data Management & Biostatistics", []),
                 ("clin_supply", "Clinical Supply Management", []),
                 ("ind", "Regulatory Interactions (IND/CTA)", []),
             ]),
            ("regulatory", "Regulatory & Compliance",
             "Achieve and maintain approval.", [
                 ("reg_strategy", "Regulatory Strategy", []),
                 ("ectd", "Submission Management (eCTD)", []),
                 ("authority", "Health Authority Engagement", []),
                 ("label", "Labeling & Claims", []),
                 ("pv_plan", "Pharmacovigilance Planning", []),
                 ("reg_intel", "Regulatory Intelligence", []),
                 ("lifecycle", "Lifecycle Management", []),
                 ("qms", "Compliance & Quality Systems", []),
                 ("global_reg", "Global Regulatory Affairs", []),
             ]),
            ("make", "Manufacturing & Quality",
             "Produce with quality, reliability and compliance.", [
                 ("process_dev", "Process Development", []),
                 ("mfg_ops", "Manufacturing Operations", []),
                 ("qa", "Quality Management (QC/QA)", []),
                 ("analytical", "Analytical Testing", []),
                 ("tech_transfer", "Tech Transfer", []),
                 ("serial", "Serialization & Traceability", []),
                 ("cmo", "CMO / CDMO Management", []),
             ]),
            ("supply", "Supply Chain & Distribution",
             "Ensure availability across markets.", [
                 ("ds_plan", "Demand & Supply Planning", []),
                 ("inventory", "Inventory Management", []),
                 ("distribution", "Global Distribution", []),
                 ("cold", "Cold Chain Management", []),
                 ("clin_logistics", "Clinical Supply Logistics", []),
                 ("wholesale", "Wholesale & 3PL Management", []),
                 ("supply_risk", "Supply Risk Management", []),
                 ("emergency", "Emergency Supply Planning", []),
             ]),
            ("access", "Market Access & Reimbursement",
             "Demonstrate value and enable patient access.", [
                 ("heor", "HEOR", []),
                 ("dossier", "Value Dossier Development", []),
                 ("payer", "Payer Engagement", []),
                 ("pricing", "Pricing & Reimbursement", []),
                 ("access_strategy", "Market Access Strategy", []),
                 ("tender", "Tender & Contract Management", []),
                 ("rwe", "Real-World Evidence", []),
                 ("hta", "Health Technology Assessment", []),
                 ("policy", "Policy & Government Affairs", []),
             ]),
            ("commercial", "Commercial & Medical Affairs",
             "Bring therapies to the right patients.", [
                 ("comm_strategy", "Commercial Strategy", []),
                 ("launch", "Product Launch", []),
                 ("sfe", "Sales Force Effectiveness", []),
                 ("med_ed", "Medical Education", []),
                 ("msl", "Medical Science Liaison", []),
                 ("kol", "KOL Engagement", []),
                 ("omni", "Omnichannel Marketing", []),
                 ("psp", "Patient Support Programs", []),
             ]),
            ("engage", "Patient Engagement & Support",
             "Improve adherence and patient outcomes.", [
                 ("journey", "Patient Journey & Experience", []),
                 ("adherence", "Adherence & Persistence", []),
                 ("support", "Patient Support Programs", []),
                 ("education", "Patient Education", []),
                 ("digital", "Digital Health & Connected Care", []),
                 ("communities", "Patient Communities", []),
                 ("advocacy", "Patient Feedback & Advocacy", []),
                 ("equity", "Health Equity & Access", []),
                 ("outcomes", "Real-World Outcomes", []),
             ]),
            ("monitor", "Post-Market Surveillance & Lifecycle",
             "Keep the therapy safe, and learn from real use.", [
                 ("pv", "Pharmacovigilance", []),
                 ("signal", "Safety Signal Management", []),
                 ("pm_studies", "Post-Market Studies", []),
                 ("pm_rwe", "Real-World Evidence", []),
                 ("line_ext", "Lifecycle & Line Extension", []),
                 ("indication", "Label & Indication Expansion", []),
                 ("competitive", "Competitive Intelligence", []),
                 ("performance", "Market Performance Analytics", []),
                 ("portfolio", "Portfolio & Pipeline Strategy", []),
             ]),
        ],
    }


def _retail():
    return {
        "key": "retail",
        "domain": "Retail",
        "subdomain": "Retail",
        "description": "Retail value chain, from customer understanding to loyalty. Embedded industry knowledge a team can edit.",
        "stages": [
            ("understand", "Customer & Market Intelligence",
             "Understand customers, markets and opportunities.", [
                 ("insights", "Customer Insights & Segmentation", []),
                 ("research", "Market Research & Trends", []),
                 ("competitive", "Competitive Intelligence", []),
                 ("location", "Location / Trade Area Analysis", []),
                 ("shopper", "Shopper Insights", []),
                 ("category", "Brand & Category Analytics", []),
                 ("pricing", "Pricing / Willingness to Pay", []),
                 ("listening", "Social & Digital Listening", []),
                 ("demand", "Demand Sensing", []),
             ]),
            ("plan", "Assortment, Planning & Allocation",
             "Plan the right products for the right places.", [
                 ("range", "Assortment & Range Planning", []),
                 ("category_mgmt", "Category Management", []),
                 ("forecast", "Demand Forecasting", []),
                 ("mfp", "Merchandise Financial Planning", []),
                 ("replenish", "Inventory & Replenishment Planning", []),
                 ("space", "Space & Layout Planning", []),
                 ("markdown", "Markdown Planning", []),
                 ("allocation", "Allocation & Replenishment", []),
                 ("supply_plan", "Supply Planning", []),
             ]),
            ("source", "Sourcing & Supplier Management",
             "Partner for quality, value and resilience.", [
                 ("onboarding", "Supplier Sourcing & Onboarding", []),
                 ("vendor", "Vendor Management", []),
                 ("contract", "Contract Management", []),
                 ("risk", "Supplier Risk & Compliance", []),
                 ("terms", "Cost & Trade Terms", []),
                 ("private_label", "Private Label / Own-Brand Sourcing", []),
                 ("ethical", "Ethical & Sustainable Sourcing", []),
                 ("performance", "Supplier Performance", []),
                 ("quality", "Product Quality & Compliance", []),
             ]),
            ("merchandise", "Merchandising & Product Management",
             "Bring the right products to market.", [
                 ("plm", "Product Lifecycle Management", []),
                 ("execution", "Merchandising Execution", []),
                 ("promo", "Pricing & Promotion Planning", []),
                 ("visual", "Visual Merchandising", []),
                 ("content", "Product Content & Digital Assets", []),
                 ("own_brand", "Own-Brand Development", []),
                 ("compliance", "Regulatory & Quality Compliance", []),
                 ("npi", "New Product Introduction", []),
                 ("eol", "End-of-Life Management", []),
             ]),
            ("logistics", "Supply Chain & Logistics",
             "Move products efficiently and reliably.", [
                 ("inbound", "Inbound Logistics", []),
                 ("fulfillment", "Distribution & Fulfillment", []),
                 ("warehouse", "Warehouse Management", []),
                 ("inventory", "Inventory Optimization", []),
                 ("network", "Network Planning", []),
                 ("fleet", "Transportation & Fleet", []),
                 ("last_mile", "Last-Mile Delivery", []),
                 ("omni_fill", "Omnichannel Fulfillment", []),
                 ("returns", "Returns & Reverse Logistics", []),
             ]),
            ("store", "Store Operations & Experience",
             "Deliver a seamless in-store experience.", [
                 ("ops", "Store Operations & Execution", []),
                 ("workforce", "Workforce Management", []),
                 ("layout", "Store Layout & Planogram", []),
                 ("merch", "In-Store Merchandising", []),
                 ("shrink", "Loss Prevention & Shrink", []),
                 ("facilities", "Store Maintenance & Facilities", []),
                 ("safety", "Safety & Compliance", []),
                 ("energy", "Energy Management", []),
                 ("store_tech", "In-Store Technology", []),
             ]),
            ("digital", "E-commerce & Digital Commerce",
             "Deliver anywhere shopping.", [
                 ("web", "Website / App Experience", []),
                 ("search", "Search & Discoverability", []),
                 ("shelf", "Digital Shelf & Content", []),
                 ("price", "Pricing & Promotions", []),
                 ("marketplace", "Marketplace Management", []),
                 ("orders", "Order Management", []),
                 ("fraud", "Payment & Fraud Management", []),
                 ("bopis", "Click & Collect / BOPIS", []),
                 ("omni", "Omnichannel Integration", []),
             ]),
            ("loyalty", "Customer Service & Loyalty",
             "Serve, retain and grow relationships.", [
                 ("contact", "Customer Service", []),
                 ("refunds", "Returns & Refund Management", []),
                 ("disputes", "Claims & Disputes", []),
                 ("rewards", "Loyalty & Rewards", []),
                 ("nba", "Personalization & Next Best Action", []),
                 ("sentiment", "Customer Feedback & Sentiment", []),
                 ("advocacy", "Community & Advocacy", []),
                 ("subscription", "Subscription & Membership", []),
                 ("c360", "Customer 360", []),
             ]),
        ],
    }


_BY_KEY = {s["key"]: s for s in (_cpg(), _pharma(), _retail())}


def get(name: str) -> dict:
    if name not in _BY_KEY:
        raise KeyError(name)
    return _BY_KEY[name]


def _meta(spec: dict) -> dict:
    return {
        "domain": spec["domain"],
        "function": "Value chain",
        "subdomain": spec["subdomain"],
        "version": 1,
        "source": "standard",
        "description": spec["description"],
    }


def domain_seed(name: str) -> tuple[dict, list[dict]]:
    """(meta, concepts) for a shipped industry. Concepts are stages, areas, and,
    for CPG, the personal-care entities a connected file is matched against."""
    spec = get(name)
    concepts: list[dict] = []
    for order, (sid, title, summary, areas) in enumerate(spec["stages"], start=1):
        stage_id = f"{name}.stage.{sid}"
        concepts.append({
            "id": stage_id,
            "term": title,
            "synonyms": [],
            "definition": summary,
            "owner": spec["domain"],
            "kind": "stage",
            "order": order,
            "stage_id": "",
            "relationships": [],
        })
        for area_id, area_name, points in areas:
            definition = summary
            if points:
                definition = summary + " Covers " + ", ".join(points) + "."
            concepts.append({
                "id": f"{name}.area.{area_id}",
                "term": area_name,
                "synonyms": points,
                "definition": definition,
                "owner": spec["domain"],
                "kind": "area",
                "order": order,
                "stage_id": stage_id,
                "relationships": [],
            })
    if name == "cpg":
        for eid, term, stage, synonyms, definition, rels in _CPG_ENTITIES:
            concepts.append({
                "id": f"cpg.entity.{eid}",
                "term": term,
                "synonyms": synonyms,
                "definition": definition,
                "owner": "CPG",
                "kind": "entity",
                "order": 0,
                "stage_id": f"cpg.stage.{stage}",
                "relationships": [{"predicate": p, "target": t} for p, t in rels],
            })
    return _meta(spec), concepts


def process_seed(name: str) -> tuple[dict, list[dict]]:
    """(meta, activities) — one activity per value-chain stage, in order."""
    spec = get(name)
    activities = []
    stages = spec["stages"]
    for order, (sid, title, summary, _areas) in enumerate(stages, start=1):
        nxt = stages[order][0] if order < len(stages) else None
        rels = [{"predicate": "precedes", "target": f"{name}.stage.{nxt}"}] if nxt else []
        activities.append({
            "id": f"{name}.stage.{sid}",
            "name": title,
            "synonyms": [],
            "definition": summary,
            "stage": title,
            "order": order,
            "owner": spec["domain"],
            "inputs": [],
            "outputs": [],
            "relationships": rels,
        })
    return _meta(spec), activities
