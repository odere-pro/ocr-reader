---
description: "ADR 0013: feature folders inside the layers."
tags: [adr, docs]
timestamp: 2026-12-12T01:57:28Z
---

# ADR 0013: Feature folders inside the layers

## Status

Accepted (2026-12-13)

## Context

- **No free text in code:** the code holds no docstrings and no comments. The why, the limits and the format quirks need a place next to the code that they explain.
- **Folder docs:** each feature folder must hold its own agent guide, open-item list and tests. The kit structure lint checks this.
- **Layers stay:** ADR 0002 splits the code into domain, application and adapters, and an import test holds it.
- **Owner request:** the owner wants each layer split by domain. A big feature gets a second level of features. The move must change as few lines as possible.
- **Core today:** the domain has 30 flat modules and the application has 29. About 600 import lines name them.

## Decision

- **Feature roots:** we will use the domain, the application and the adapters as feature roots. The source root is the one fixed folder.
- **Domain features:** we will put the modules of one part of the domain in one feature. The feature takes the name of its most-used module. For example, the report feature holds the report module.
- **Re-exports:** we will let a feature package re-export the names that other features import. Thus most old import lines stay as they are. Only the imports of the smaller modules change.
- **Second level:** we will give a feature over 1,000 lines sub-features, and it becomes a feature root too. Only the pipeline is that big. Its stages are extract, transform and output.
- **Import rule:** we will let a domain feature import only domain features. An application feature imports only core features. No core feature imports an adapter, and the core features have no import cycle. The architecture test holds each rule.
- **Inner imports:** inside a feature, and between the pipeline stages, we will import the inner module. Thus no code asks a half-loaded package for a name.
- **Tests beside the feature:** we will move a test into the feature that it tests or names. Tests of several features and end-to-end tests stay in the top test folder.
- **Kit lint:** we will use the kit structure lint as it is. We run it in the mode that finds tests anywhere in a feature.

## Consequences

- **Fewer edits:** about 420 of 600 core import lines stay. The others name the inner module.
- **Two paths for a name:** a name is importable from its feature and from its inner module. Patches in tests use the inner module, because the code reads its names there.
- **Nested roots:** the kit lint cannot nest roots when it looks for a test folder. The pipeline has no test folder of its own, and its stage tests sit in the stages.
- **Packaging:** the wheel and the coverage gates leave out the test folders inside the source.
- **Revisit when:** another feature grows over 1,000 lines, or the kit structure lint supports nested roots in its folder mode.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Folder docs | `make lint structure`, `tests/test_feature_folders.py::test_each_feature_folder_has_docs_and_tests` | A feature folder has no `AGENTS.md`, no `TODO.md` or no tests |
| Feature roots | `tests/test_feature_folders.py::test_structure_keys_name_every_feature_root` | A feature root is not in the structure keys of the kit configuration |
| Import rule | `make lint layers`, `tests/test_architecture.py::test_core_does_not_import_adapters` | A core feature imports an adapter |
| No import cycle | `tests/test_architecture.py::test_core_features_have_no_import_cycle` | Two core features import each other, also through a third |
| No free text in code | `make lint code`, `tests/test_no_free_text.py::test_code_and_config_have_no_free_text` | A module holds a docstring or a comment |
| Packaging | `tests/test_feature_folders.py::test_wheel_and_coverage_leave_out_feature_tests` | The wheel or a coverage gate takes a test folder inside the source |
