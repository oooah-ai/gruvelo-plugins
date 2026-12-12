# /gruvelo:capture

Show or change local Memory capture settings in `~/.config/gruvelo/capture.json`.

- `mode`: `gruvelo` (Gruvelo sessions only) or `all` (every session into the chosen workspace). Missing or invalid file means off.
- `all_sessions_workspace`: workspace id when mode is `all`.
- `excluded_prefixes`: absolute folder prefixes to skip.
- `model`: optional model override for the capture child runs.

Do not put secrets in this file. Server consent and Settings remain the authority for whether saves are allowed.
