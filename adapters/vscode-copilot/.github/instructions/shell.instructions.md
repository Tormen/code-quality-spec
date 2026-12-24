---
applyTo: "**/*.sh"
---

# Shell

<!-- rendered by tools/render-adapters from SPEC.md 7418998a8e01; do not edit here -- edit the spec and re-render -->

## Mechanical checks

`shellcheck -s <shebang dialect>`, `<shell> -n`; a gate refuses GNU-only flags in a script that targets BSD userland (`head -N`, `sed -r`, `sed -i` without a suffix, `grep -P`, `xargs -r`, `date -d`, `find -printf`, `find -newermt @<epoch>`, `stat -c`)

The `secret` and `crash-safe` checks of the repo-wide instructions apply with particular force in shell: no secret literal in a command, every write via a temporary file and rename.
