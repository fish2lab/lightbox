#!/bin/sh
# Installs Lightbox for the current user. Safe to run again.
set -eu
repo=$(cd "$(dirname "$0")" && pwd -P)
bin="$HOME/.local/bin"
export PATH="$bin:$PATH"

command -v uv >/dev/null 2>&1 || { echo "Installing uv (Python manager)..."; curl -LsSf https://astral.sh/uv/install.sh | sh; }
echo "Installing dependencies into $repo/.venv ..."
uv sync --quiet --project "$repo"

mkdir -p "$bin"
cmd="$bin/lightbox"
if [ -e "$cmd" ] && ! grep -q "lightbox launcher" "$cmd" 2>/dev/null; then
  echo "Left $cmd alone: it belongs to something else. Use $repo/.venv/bin/lightbox instead."
else
  printf '#!/bin/sh\n# lightbox launcher\nexec "%s/.venv/bin/lightbox" "$@"\n' "$repo" > "$cmd"
  chmod +x "$cmd"
fi

for home in "$HOME/.claude" "$HOME/.agents"; do
  [ "$home" = "$HOME/.agents" ] || [ -d "$home" ] || continue
  mkdir -p "$home/skills"
  link="$home/skills/lightbox"
  if [ -L "$link" ] || [ ! -e "$link" ]; then
    ln -sfn "$repo/skills/lightbox" "$link"
    echo "Skill: $link"
  else
    echo "Left $link alone: it is not a link made by this script."
  fi
done

"$repo/.venv/bin/lightbox" doctor
echo "Installed. Next: lightbox look <folder of photos>   (guide: $repo/skills/lightbox/SKILL.md)"
