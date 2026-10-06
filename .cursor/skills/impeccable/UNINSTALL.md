# Uninstall Impeccable + UI/UX Pro Max (Maestro)

No npm was used. Remove these paths and the catalog/prompt lines.

## 1. Clones (host)

```bash
rm -rf /root/outils/impeccable /root/outils/ui-ux-pro-max-skill
rm -f /root/outils/UNINSTALL-ui-design-skills.md
```

## 2. Cursor skill symlinks (host)

```bash
rm -f /root/.cursor/skills/impeccable /root/.cursor/skills/ui-ux-pro-max
```

## 3. Maestro wrappers (git)

Delete:

- `/root/bots/maestro/.cursor/skills/impeccable/`
- `/root/bots/maestro/.cursor/skills/ui-ux-pro-max/`

Revert the opt-in paragraph in `prompts/ca-lu-zero.md` and
`prompts/ca-lu-zero.example.md`.

## 4. Catalog + context (host-local, not in git)

Remove the `impeccable` and `ui-ux-pro-max` objects from
`catalog/hosts/lu-zero.json`.

```bash
rm -rf /root/bots/maestro/contexts/impeccable /root/bots/maestro/contexts/ui-ux-pro-max
```

Drop the two bullets in `contexts/maestro/CONTEXT.md` if present.

## 5. Confirm nothing leftover

```bash
test ! -e /root/outils/impeccable
test ! -e /root/.cursor/skills/impeccable
test ! -e /root/.impeccable
rg -n "impeccable|ui-ux-pro-max|uipro" /root/.cursor /root/bots/maestro/prompts /root/bots/maestro/catalog || true
```

Do **not** leave `npx impeccable`, `uipro init`, or hooks in product repos.
If a product tree got `PRODUCT.md` / `DESIGN.md` from a later mutate session,
delete those only with Luipy scoped OK.
