#!/usr/bin/env bash
# build-release.sh: build every file of one release into dist/release.
#
#   bash scripts/build-release.sh <checkout of the tag> <tag>
#
# Needs npm, and the tools from requirements-release.txt. Publishes nothing. The
# checkout can be older than this script.

set -euo pipefail

TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$1"
TAG="$2"
VERSION="$(node -p "require('./package.json').version")"
if [ "$TAG" != "v$VERSION" ]; then
  echo "Tag $TAG does not match package.json version $VERSION" >&2
  exit 1
fi
if [ -e dist ]; then
  echo "dist/ already exists. Remove it first, so that no old file is released." >&2
  exit 1
fi

mkdir -p dist
npm pack --ignore-scripts --pack-destination dist
python -m build --no-isolation
python -m twine check --strict dist/*.whl dist/*.tar.gz
python scripts/gen-sbom.py --out dist/youcisla-swarm.cdx.json
python "$TOOLS/release_notes.py" CHANGELOG.md "$VERSION" > dist/release-notes.md
python scripts/package-release.py --artifacts \
  dist/*.tgz dist/*.whl dist/*.tar.gz dist/youcisla-swarm.cdx.json dist/release-notes.md
python "$TOOLS/release_files.py" write dist/release \
  --version "$VERSION" --tag "$TAG" --commit "$(git rev-parse HEAD)"
python "$TOOLS/release_files.py" verify dist/release --version "$VERSION" --tag "$TAG"
