#!/bin/sh
# Starts iDotControl on macOS and Linux. Sets it up first if necessary. Options are passed on, for example:
#   ./start.sh --lan
set -eu

# Follows a symbolic link, so that the script can be started from anywhere, such as the desktop.
script=$0
while [ -L "$script" ]; do
  target=$(readlink "$script")
  case $target in
    /*) script=$target ;;
    *) script=$(dirname "$script")/$target ;;
  esac
done
cd "$(dirname "$script")"

fits() {
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null
}

# Without its package for virtual environments, Debian and Ubuntu leave one behind that lacks pip.
if ! fits .venv/bin/python || ! .venv/bin/python -c 'import pip' 2>/dev/null; then
  python=
  for each in python3 python3.14 python3.13 python3.12 python3.11; do
    if fits "$each"; then
      python=$each
      break
    fi
  done
  if [ -z "$python" ]; then
    echo "iDotControl needs Python 3.11 or newer. Please install it from https://www.python.org or your system's packages." >&2
    exit 1
  fi
  echo "Setting up iDotControl, this happens only once…"
  "$python" -m venv --clear .venv
fi

# After an update other libraries may be needed. The copy shows what was installed last.
installed=.venv/installed-pyproject.toml
if ! cmp -s pyproject.toml "$installed"; then
  echo "Installing the necessary libraries…"
  # Recent versions of pip show a warning about this kind of installation that means nothing here.
  PYTHONWARNINGS='ignore:Editable installation' \
    .venv/bin/python -m pip install --quiet --disable-pip-version-check -e .
  cp pyproject.toml "$installed"
fi

exec .venv/bin/python -m idotcontrol "$@"
