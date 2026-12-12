---
title: "QMTL Documentation Policy"
tags: [architecture, documentation, design]
author: "QMTL Team"
last_modified: 2026-12-13
---

# QMTL Documentation Policy

Contributors and reviewers should identify the owner of a change first. Define each contract in one place. Elsewhere, link to the definition and explain only its local consequences. Readers can start with the [architecture map](README.md).

## Choose the source for each change

| Change | Document to update | Scope |
| --- | --- | --- |
| Alternatives and verification plans | [Design](../design/README.md) | State assumptions, counterexamples and open questions. |
| Criteria for placing a feature | [Design principles](design_principles.md) and the relevant semantic type, capability or decision rule | Keep implementation classes and deployment steps separate. |
| Service responsibilities, transitions and invariants | [Normative architecture](architecture.md) and the module that owns the contract | Describe boundaries in the overview and algorithms and protocols in the module. |
| Inputs and results users depend on | [Product contracts](../contracts/README.md) | Keep operator approvals separate. |
| Coverage and evidence | [Implementation traceability](implementation_traceability.md) | Map each Concept ID to status, code and representative tests. |
| Deployment, approvals, incidents and audit | [Operations](../operations/README.md) | Link to contracts and describe procedures. |
| Upgrades for existing users | [Migration guides](../guides/migration_bc_removal.md) | Leave a pointer and transition guidance at the old location. |

For instance, define the inputs to the node identity hash only in [DAG Manager](dag-manager.md). Put SDK upgrade steps in [NodeID migration](../guides/migration_nodeid_blake3.md) and review the impact alongside regression tests.

## From proposal to implementation

1. Keep proposals in `design/` and link to relevant contracts and existing Concept IDs. Distinguish intentional changes from behavior to preserve.
2. Record adopted decisions in the owning documents. Update traceability when code and test evidence are available. Link checks and behavioral verification provide different evidence.
3. Remove duplicate proposal text after adoption. Preserve useful rationale in `archive/` with `status: archived`. Direct readers to the [Icebox index](../design/icebox.md) for deferred ideas as reference only.

## Before publication

Match paths, heading structure and relative links between the Korean source and [English translation](../guides/docs_internationalization.md). Register published pages in `mkdocs.yml`. Keep individual deferred ideas and drafts awaiting translation in `not_in_nav`.

- Run `uv run python scripts/check_design_drift.py` to check connections to implementation evidence.
- Run `uv run python scripts/check_docs_links.py` to check Korean paths and links.
- Run `uv run python scripts/check_i18n_core_parity.py` to compare core document structure across languages.
- Run `uv run mkdocs build --strict` to build the site.
