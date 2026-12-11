---
name: manage-logic-rules
description: Consolidate a CFX event's flow rules after an addition, removal, or change. Merge duplicates and resolve conflicts.
---

# CFX Rule Refiner Skill

## When to use

Use this skill when the user want to manage/maintain logic rules for a CFX topic

## Goal

Generate a clean, consistent, updated full rule set.

Do not only return the changed rule.
Always return the full updated rule list.

## Input expectation

The user may provide:
- topic name
- current rules
- change request

If the topic is not provided, infer it from the rules if possible.

## Core workflow

1. Understand the current rule set.
2. Understand and apply the user's requested change.
3. Review the whole rule set.Check is there any duplication, overlap, comflict in the updated rule set and fix any problem.
4. Make sure the logic and conditions of every rule are clearly defined to be translated to a validation program.
5. Preserve important lifecycle constraints.
6. Return the complete updated rule set.

## Review criteria

Check:

### Duplicate
Two rules are duplicate if they have:
- same trigger condition
- same required behavior
- same related events

## Output format

Return in this format:

### Updated Rules
R1. ...
R2. ...
R3. ...

### Change Summary
- Clarify whether the requested update from user get performed successfully,
- Notify user any merge/delete decision made by you.

### Reply requiremenms
Keep the reply short, precise and professional.
