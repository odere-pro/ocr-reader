# ADR 0013: Feature folders inside the layers

## Status

Accepted (2026-12-12)

## Context

- **No free text in code:** the code holds no docstrings and no comments. The why, the limits and the format quirks need a home next to the code that they explain.
- **Folder docs:** the kit structure lint wants each feature folder to hold its own agent guide, its own open-item list and its own tests.
- **Layers stay:** ADR 0002 splits the code into domain, application and adapters, and an import test holds it. A layout that breaks the layers breaks that test and that decision.
- **Where features are today:** the adapters are already one folder per feature: readers, models, banks, recipes, store, telemetry, dashboard, cli, api, mcp, worker and container. The domain and the application are flat packages of about 30 modules each, and many modules import each other.
- **Tests:** 128 test modules sit in one top folder. About 45 of them test one adapter only. The rest test the core or cross several features.

## Decision

- **Feature root:** we will make the adapters layer the one feature root. Each adapter folder is a feature, with an agent guide, an open-item list and a test folder.
- **Fixed folders:** we will keep the source root, the domain and the application as fixed folders. Each has an agent guide in the folder-doc shape, and an open-item list when it has open items. We do not split them into sub-packages now.
- **Tests beside the feature:** a test module moves into the test folder of an adapter. It moves when it tests that adapter only or carries its name. Tests of the core, of several features and end to end stay in the top test folder, with the shared fixtures, corpus, cassettes and snapshots.
- **Facts move with the code:** the facts of the old docstrings and comments go to the agent guide of their folder. Open items go to its open-item list, with who decides.
- **One map:** the agent guide of the source root holds the map of features, the import rules and the steps to add a feature.
- **Kit lint:** we will use the kit structure lint and its settings as they are. Then the switch from the local branch to a kit release is a pin change only.

## Consequences

- **Imports stay:** no module of the source moves, so no import path changes and the layer test stays as it is.
- **Packaging:** the wheel must leave out the test folders inside the source. The coverage gates must leave out the test modules there too.
- **Test discovery:** pytest finds tests in the source folder too. The shared fixtures move to a root conftest, so tests in both places use them.
- **Wall time:** the move must keep the suite inside its 60 s budget. The run is the same set of tests in new places.
- **Later split:** the domain and the application can become feature roots later, in their own decision, when a split of their modules pays off.
- **Revisit when:** the kit structure lint changes its codes or keys, or a second deployable splits out of the package.
