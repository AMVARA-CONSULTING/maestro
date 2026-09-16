# Context packs (host-local)

Per-project `CONTEXT.md` trees live here on the Maestro host only.

They describe paths, compose layouts, and ops notes for catalogued projects.
Do **not** commit real packs to a shared remote.

Shape:

```text
contexts/<project-id>/CONTEXT.md
```

The catalog field `context` points at this relative path (for example `contexts/maestro`).
