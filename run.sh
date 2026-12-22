#!/usr/bin/env bash
set -e

{
  if [ ! -f "nova.zip" ]; then
    echo "Error: 'nova.zip' not found in $(pwd). Upload nova.zip to the repo root first."
    exit 1
  fi

  rm -rf app/src .github/workflows
  unzip -o "nova.zip"
  rm -f "nova.zip" run.sh
  git add -A
  git commit -m "Nova 0: unified :8080 llama-server client, Light/Dark UI fix, clean Termux guide, full version sweep"
  git push --force
  echo "Done! Nova 0 pushed to GitHub."
}
