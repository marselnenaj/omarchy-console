# Contributing

Reports and fixes are welcome, especially from people with other capture cards and consoles:
I could only test an Elgato Cam Link 4K with a PlayStation 5.

## Reporting a card or console

Open an issue with the bug report template. The most useful facts are the card's name and USB
ID (`lsusb`), the modes it offers (`v4l2-ctl -d /dev/videoN --list-formats-ext`), the console and
what you saw. `console-capture status` prints everything Console found as one line of JSON.

## Working on the code

```sh
git clone https://github.com/marselnenaj/omarchy-console
cd omarchy-console
python3 -I -m unittest discover -s tests   # engine and catalog tests, no hardware needed
omarchy plugin validate .
```

To try a change on your desktop, copy the folder to
`~/.config/omarchy/plugins/io.github.marselnenaj.console-capture` and run `omarchy restart shell`
after QML changes. Changes to `mpv/*.lua` apply when the player starts again.

- Python (helper and engine) uses only the standard library and keeps device parsing in plain
  functions that the tests feed with recorded dumps (`tests/fixtures`).
- Every user-visible string lives in `i18n/en.json`; add a key there and to every other catalog
  (the tests check keys and placeholders). Translations from native speakers are very welcome.
- Write comments and commit messages in plain English: what changed and why.
- Frame generation changes: measure with `tests/bench-framegen.py` before and after and put the
  numbers in the pull request.

## Licence

By contributing you agree that your contribution is released under the MIT licence of this
project.
