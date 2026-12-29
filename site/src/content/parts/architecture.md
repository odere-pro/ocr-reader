---
description: "Home page part 4: the images, the layers, the model call and the main decisions."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# How the parts fit together

One core does the work. The command, the API and the other ways in all call that core and get the same result.

## The big picture

In containers, the app has two parts. The core reads files and has no way out to the network. A small second program, the sidecar, holds the only route to the local model.

![The core, the sidecar and the only route out](../../../../docs/diagrams/target-architecture.svg)

## The layers of the code

The rules about statements are in the center. They know nothing about files, databases or models. The outer layers connect them to the world. A check fails when code imports in the wrong direction.

![The layers and the import rules](../../../../docs/diagrams/module-layout.svg)

## One model call

The model gets one call at a time, with a time limit. A failed call gives a fixed error code, and the app does not repeat it.

![One call to the model and its failure codes](../../../../docs/diagrams/model-call.svg)

## When the model is not there

If the sidecar is down, a file that needs the model fails with a clear code. The app does not wait without end.

![What happens when the sidecar is down](../../../../docs/diagrams/sidecar-down.svg)

## The main decisions

Each big choice has a short record with the problem, the decision and its cost.

| Decision | Why | Record |
|---|---|---|
| One local model, and check every result | A model can be wrong in a way that looks right | [ADR 0001](../../../../docs/adr/0001-model-and-architecture.md) |
| Code before the model | The same file gives the same answer each time | [ADR 0003](../../../../docs/adr/0003-deterministic-first.md) |
| Local only | Statements are private | [ADR 0004](../../../../docs/adr/0004-local-only-security.md) |
| One service for all interfaces | The command and the API must not disagree | [ADR 0006](../../../../docs/adr/0006-one-service-three-interfaces.md) |
| Limits are tests | Nobody notices a broken limit that no test checks | [ADR 0007](../../../../docs/adr/0007-quality-limits-as-tests.md) |

The [architecture guide](../../../../docs/architecture.md) and the [system design](../../../../docs/system-design.md) have the details.
