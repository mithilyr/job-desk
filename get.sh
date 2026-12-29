#!/bin/sh
# Installs or updates Job Desk on macOS and Linux. Needs no administrator rights. Your data is kept elsewhere, so it is never touched.
# Use: open a terminal and paste   curl -fsSL https://raw.githubusercontent.com/mithilyr/job-desk/main/get.sh | sh
set -e
main() {
  folder="${JOB_DESK_FOLDER:-$HOME/job-desk}"
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || {
    echo "Job Desk needs Python 3.10 or newer. Get it from https://www.python.org/downloads/, then paste the same line again."; exit 1; }
  if [ -d "$folder/.git" ]; then echo "$folder is a git copy. Update it with 'git pull', then run install.sh."; exit 1; fi
  echo "Downloading Job Desk."
  mkdir -p "$folder"
  temp="$(mktemp -d)"
  trap 'rm -rf "$temp"' EXIT
  curl -fsSL https://github.com/mithilyr/job-desk/archive/refs/heads/main.tar.gz -o "$temp/a.tar.gz"
  tar -xzf "$temp/a.tar.gz" -C "$folder" --strip-components 1
  sh "$folder/install.sh"
  echo "Open it any time with: $folder/start.sh"
  [ -n "$JOB_DESK_NO_OPEN" ] || (nohup "$folder/start.sh" >/dev/null 2>&1 &)
}
main
