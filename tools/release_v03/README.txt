Android Fonts V0.3 release preparation — Cain
Close tModLoader, then run python3 install_release.py.
Supports an existing V0.2 or V0.2.1 source project. No runtime code or font atlas changes.
If previous font notices are absent, fontTools and fc-match are required to generate them.
Font provenance is inferred from current installed fonts, not proven from V0.2 input hashes.
Review notices and investigate client.log before public release.
Restore: python3 install_release.py --restore
Build + Reload in tModLoader, test, then Publish > Private.
Upload media/comparison.png and media/banner.png on the Workshop item page after it exists.
