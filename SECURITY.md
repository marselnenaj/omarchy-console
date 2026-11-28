# Security

Console runs as your user inside the Omarchy shell. It opens no network connections; only the
optional frame generation setup downloads source code (mpv and RIFE from GitHub) and asks before
installing packages with `sudo pacman`.

If you find a security problem, please report it privately through GitHub's
"Report a vulnerability" on this repository instead of a public issue.
