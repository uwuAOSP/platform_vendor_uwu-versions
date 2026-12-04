# uwuAOSP Versions

This repository owns the canonical uwuAOSP version fields and immutable release
manifests. It does not contain product implementation code.

`version.mk` selects the version file using the build's
`RELEASE_PLATFORM_SDK_VERSION_FULL` flag. Android Make does not allow direct
access to `TARGET_RELEASE`.

| Target release | Full SDK version | Version file | Development manifest branch | Latest snapshot |
| --- | --- | --- | --- | --- |
| `cp2a` | `37.0` | `versions/17.0.mk` | `uwu-17.0` | `default.xml` |
| `cp4a` | `37.2` | `versions/17.2.mk` | `uwu-17.2` | `17.2.xml` |

Each version file stores integer fields:

```make
UWU_VERSION_MAJOR := 17
UWU_VERSION_QPR := 0
UWU_VERSION_REVISION := 1
```

To freeze the current development manifest without syncing the Android source
tree, use an existing checkout:

```bash
python3 tools/freeze_manifest.py \
    --revision 001 \
    --version-file versions/17.0.mk \
    --repo-root ../.. \
    --output /tmp/17.0.001.xml
```

The command can instead initialize `platform_manifests` in a temporary
directory. It runs `repo init` and `repo manifest`, but never `repo sync`.

`normalize_manifest.py` is available separately when only effective branch and
tag revisions need to be materialized. Existing output files are immutable:
the tools accept an identical retry and reject different content.

Each snapshot entry includes the latest release manifest for its line.
`17.2.xml` is created when the first 17.2 snapshot is published.

AOSP projects (`remote="aosp"`) intentionally retain their effective tag or
branch revision and are not SHA-resolved. All other remotes are SHA-pinned in
the frozen manifest.

Please note that generating sha1 from local source tree is NEVER allowed.

## GitHub Actions

Run the `Release Snapshot` workflow manually, select `cp2a` or `cp4a`, and
enter a revision greater than the revision stored for that line. A stored
revision of `0` is allowed before the first release; enter `001` to publish
it. Revision `000` cannot be published. The workflow accepts the current
release revision for retries. It initializes `platform_manifests` in a
temporary directory, never runs `repo sync`, freezes the manifest with 32
workers, creates archive refs for controlled repositories, and commits the
release in two stages. It first pushes a version-state commit and waits five
seconds so the new commit is visible to remote SHA resolution; the frozen
manifest then pins this repository to that version-state commit. A second commit
publishes the immutable manifest. If a run fails between these stages, rerun it
with the same revision to resume.

Both lines create archive refs for `uwuAOSP` projects. The `cp4a` workflow
also creates archive refs for `uwuAOSP-external` projects.
Repositories pinned to one SHA use `refs/uwu/archive/<version>`. When multiple
checkout paths pin the same repository to different SHAs, each distinct SHA
gets `refs/uwu/archive/<version>-<full-sha>`.
