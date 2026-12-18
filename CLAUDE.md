# Shared skills and hooks

Markus owns the purpose of this project. You can decide how to implement it.

## Structure

- `AGENTS.md` links to `CLAUDE.md`. Keep the filename case exact.
- Each skill lives in `<skill-name>/`. Superseded versions live in `_archive/`.
- `hooks/` holds the shared hooks and their tests.

## Skill Authoring

Give each `SKILL.md` YAML frontmatter with a `name` and a `description`
that includes the phrases users will use to invoke it.

- Keep `SKILL.md` focused. Move reference material to companion files (DOMAINS.md, REFERENCE.md).
- For read-only skills, limit any `allowed-tools` grants to the reads needed.
- Test discovery in a fresh session with a prompt matching the trigger phrases.
- For HTTP API wrappers follow [the API conventions](references/api-skill-conventions.md)
  for `--limit`, structured output, error bodies and rate limiting.

## Discovery and checks

- Select skills in the user or project `.claude/skills/` directory.
  [Discovery and sync](README.md#cross-tool-discovery) explains the mirrors.
- Run focused hook tests with `uv run --locked python3 -m pytest` and the
  relevant test paths. Use `just -f ~/Projects/justfile hooks-health`
  to check the generated mirrors and exercise the installed hooks.
