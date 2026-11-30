# Plan — <Work ID>

## Inputs and constraints

<Requirement/source revisions, nearest project instructions, effective policy and requested delivery.>

## Approach

<Smallest correct design using the repository's architecture. Include only meaningful tradeoffs.>

## Projects, contracts and dependencies

| Project | Verified files / symbols | Change | Depends on |
|---|---|---|---|
| <id> | <paths and symbols> | <behavior> | <task/project IDs> |

## Data and generated code

<Input changes, actual generator commands, configured generated paths, migration approval if needed.>

## Verification and review

| Acceptance criterion | Check / command | Expected evidence |
|---|---|---|
| AC-1 | <actual command> | <observable result> |

Contract-driven features add a design row per required registered check (oracle plus a negative control that must fail):

| Check | Oracle and negative control |
|---|---|
| gen.reproduce | generated-tree oracle; negative control: change a generated file without reproducing the generator output |

## Isolation, delivery and risks

<Worktree ownership for parallel work, deliverable, authority gates and relevant recovery concerns.>
