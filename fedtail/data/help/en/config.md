# Settings

All the settings live in the config, `config.toml`; the settings window (≡ → "Settings…") edits
the same file. How it works, and where the full reference is.

## How the config works

- ≡ → "Open config" — `config.toml` in your editor. Changed it — restart fedtail.
- The settings window writes to the file at once, at each change, only the lines it must — the
  explanations and your comments stay. The file as it was before this run's first change is
  kept next to it as `config.toml.bak`. The config is a link (kept with your dotfiles)? The real
  file is written, the link stays.
- Want less on the screen at once? The top of the settings window has "Look: Full · Minimal"
  (a row at the top of the settings in the terminal and on the page, on the phone's settings
  page too; `fedtail --look minimal` from a terminal). It only writes ordinary settings
  (post buttons, counts, the lane's and the window's tools, the status bar, the editor's
  controls…) into the file, each of which you can change after; "Full" puts them back to
  the defaults. Read at the start: restart.
- Every setting is in it, by chapter, each with its default value and an explanation.
- A value you wrote stays yours even when a new version changes the default. Want the program's
  default — comment the line out.
- A new version brought settings — fedtail says so at start. ≡ → Settings → "Add the new
  options" (on the phone too), or `fedtail --update-config`, adds them to the right chapters
  with explanations, `--rebuild-config` rebuilds the file anew with your
  values. The old file stays as `config.toml.bak`.
- The full reference of the running version always lies next to it — `config.example.en.toml`
  and `config.example.ru.toml`. Updates take the explanations in your file's language.

## Reference

Every setting with its default and explanation, in tables by chapter →
[the settings reference](ref/config.md).

Which feature which setting turns on → [the feature list](ref/features.md).
