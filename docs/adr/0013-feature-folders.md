# ADR 0013: Feature folders inside the layers

## Status

Accepted (2026-12-13)

## Context

- **No free text in code:** the code holds no docstrings and no comments. The why, the limits and the format quirks need a home next to the code that they explain.
- **Folder docs:** the kit structure lint wants each feature folder to hold its own agent guide, its own open-item list and its own tests.
- **Layers stay:** ADR 0002 splits the code into domain, application and adapters, and an import test holds it.
- **Owner request:** the owner wants each layer split by domain. A big feature gets a second level of features. The move must change as few lines as possible.
- **Core today:** the domain has 30 flat modules and the application has 29. About 600 import lines name them.

## Decision

- **Feature roots:** the domain, the application and the adapters are feature roots. The source root is the one fixed folder.
- **Domain features:** each feature holds the modules of one part of the domain. It takes the name of its most-used module, for example the report feature holds the report module.
- **Re-exports:** a feature package re-exports the names that other features import. Thus most old import lines stay as they are, and only the imports of the smaller modules change.
- **Second level:** a feature over 1,000 lines gets sub-features and becomes a feature root too. Only the pipeline is that big. Its stages are extract, transform and output.
- **Import rule:** a domain feature imports only domain features. An application feature imports only core features. No core feature imports an adapter, and the core features have no import cycle. The architecture test holds each rule.
- **Inner imports:** inside a feature, and between the pipeline stages, code imports the inner module. A half-loaded package is then never asked for a name.
- **Tests beside the feature:** a test moves into its feature when it tests that feature or carries its name. Tests of several features and end to end stay in the top test folder.
- **Kit lint:** we use the kit structure lint as it is, in the mode that finds tests anywhere in a feature.

## Consequences

- **Fewer edits:** about 420 of 600 core import lines stay. The others name the inner module.
- **Two paths for a name:** a name is importable from its feature and from its inner module. Patches in tests use the inner module, because the code reads its names there.
- **Nested roots:** the kit lint cannot nest roots when it looks for a test folder. The pipeline has no test folder of its own, and its stage tests sit in the stages.
- **Packaging:** the wheel and the coverage gates leave out the test folders inside the source.
- **Revisit when:** another feature grows over 1,000 lines, or the kit structure lint supports nested roots in its folder mode.
