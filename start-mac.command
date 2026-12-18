#!/bin/bash
cd "$(dirname "$0")" || exit 1
python3 -m harnessdna desktop
result=$?
if [ "$result" -ne 0 ]; then
  echo 'HarnessDNA could not start. Install Python 3.11+ with Tk from python.org.'
  read -r -p 'Press Enter to close.'
fi
exit "$result"
