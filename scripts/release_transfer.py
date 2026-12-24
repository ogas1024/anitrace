"""Select only an already-tested image from this repository's release manifest."""
import argparse
import json
from pathlib import Path

from release_metadata import DIGEST, PLATFORMS, REVISION, TAG, receipt, require


def select_image(manifest, repository, tag, platform):
    require(TAG.fullmatch(tag) is not None, 'Invalid release tag')
    require(platform in PLATFORMS, 'Invalid platform')
    image = 'ghcr.io/' + repository.lower()
    # Published manifests retain the repository spelling used at release time.
    source = manifest.get('repository')
    require(manifest.get('tag') == tag and isinstance(source, str) and source.isascii()
            and source.lower() == repository.lower(), 'Release identity mismatch')
    require(manifest.get('image') == image, 'Unexpected image repository')
    revision = manifest.get('source_revision', '')
    require(REVISION.fullmatch(revision) is not None, 'Invalid source revision')
    require(DIGEST.fullmatch(manifest.get('digest', '')) is not None, 'Invalid index digest')
    rows = manifest.get('platforms', [])
    require(len(rows) == 2 and {row.get('platform') for row in rows} == PLATFORMS, 'Require two tested platforms')
    for row in rows:
        expected = receipt({'tag': tag}, row.get('digest', ''), revision, row['platform'])
        require(row == expected, 'Untested or mixed-source receipt')
    row = next(row for row in rows if row['platform'] == platform)
    return {'image': image + '@' + row['digest'], 'revision': revision, 'version': tag[1:],
            'local_tag': f"anitrace:{tag[1:]}-{revision[:7]}-{platform.split('/')[1]}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--platform', choices=sorted(PLATFORMS), required=True)
    parser.add_argument('--github-output', type=Path, required=True)
    args = parser.parse_args()
    values = select_image(json.loads(args.manifest.read_text()), args.repository, args.tag, args.platform)
    with args.github_output.open('a') as output:
        output.write(''.join(f'{key}={value}\n' for key, value in values.items()))


if __name__ == '__main__':
    main()
