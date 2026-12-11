# Published photographs

The photographic sources listed in `tools/photo-assets.json` live in the public Backblaze photo archive. Each mapping records its SHA-256, former Git path and existing site URL. The Pages build restores verified inputs when a generator needs a local file. Its final publication step points photo references to Backblaze and maintains old image URLs as web views.

For a local build, run `python3 tools/photo_assets.py hydrate` before the usual build command. Restored build inputs are ignored by Git. Work in a separate build checkout when local photo space is limited. The helper refuses to replace an edited local source.

Only run the publication step against a disposable generated directory. The production workflow records the exact command. Edit the source photograph in its authoritative photo archive, verify the new Backblaze object, and update the mapping before releasing a new version.
