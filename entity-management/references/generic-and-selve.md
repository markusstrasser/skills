# Entity Management — Selve, Health/Genomics, and Generic Template

> Moved faithfully from `entity-management/SKILL.md`. Use for `selve`, personal health, genomics, general knowledge, or any repo without its own entity schema.

## Selve / General Entity Files

Use `docs/entities/<category>/<entity-name>.md` unless local docs say
otherwise.

Required frontmatter for search elevation:

```yaml
---
title: "Entity Name - Short Description"
date: YYYY-MM-DD
last_reviewed: YYYY-MM-DD
tags: category, entity-type, topic1, topic2, key-person-name
summary: "One-line summary covering the entity's domain vocabulary"
---
```

Tags should include search vocabulary, not only the entity type. Missing tags
make entities invisible in retrieval.

Health/genomics confidence tiers:

- **T3:** lab-confirmed, guideline-backed, database-verified.
- **T2:** multiple independent sources agree.
- **T1:** single source confirmed.
- **T0:** claimed but unchecked; mark `[UNVERIFIED]`.

## Generic Template

```markdown
# Entity Name

> One-line description. Category: <type>.

## Key Facts

| Fact | Source | Date Verified |
|------|--------|---------------|
| ... | DOI/URL/database ID | YYYY-MM-DD |

## Narrative Summary

Sourced prose. Every paragraph ends with citations.

## Open Questions

- What remains unresolved?
- What would change the assessment?

## Cross-References

- Related: [entity](../category/entity.md)

## Changelog

- YYYY-MM-DD: Created with initial findings from [source].
- YYYY-MM-DD: [CORRECTED] claim X based on [new source].
```
