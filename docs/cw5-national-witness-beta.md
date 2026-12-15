# CW5 national witness — internal iPhone candidate, not certified

Decision: 15 December 2026. Continue toward internal device validation despite missed
album coverage targets (not a change to route, access, distance or return-proof rules).
The existing public app and its live flag stay unchanged.

- Exact offline index: `c40695b91ae6ede63c03a86b3d1a92e4bccae7cc2ad439fb0e4a363f6892c6d8`.
- 1,594 authenticated packs; 136 explicitly empty owners. The index remains
  `local-qualification-not-live` with experimental witness policy v2; it has no live certificate.
- Scope, independent terrain sample and inter-region parity: 49321732852, 49355876403, 49386907216.
- Integrated replay 49404432097: 176/200 positions. Fresh independent sample
  49404727022: 162/200; rural 59/80, urban 103/120. No reported technical errors.
  Neither passed the old coverage thresholds. Samples are not population weighted.
- Assemble only existing verified packs; do not rebuild. Host under a new immutable
  prefix derived from the exact index hash on the already configured R2 bucket.
  Do not overwrite or delete the older candidate. Guard: projected bucket size
  <=18 GB (revised with user agreement after the 14.18 GB inventory; projected 16.45 GB). Preserve every source and both networks. This is a bucket-level bound, not a guarantee of account-wide charges. The cap has no effect on iPhone package size.
  No new bucket/service, no account configuration changes.
- Verify every uploaded object's full hash, then the index, then actual HTTPS
  CORS and Range reads. If the host rejects the new prefix, stop and keep current app.
- Next: actual hosted reader parity, matching catalogue revision, and branch-scoped
  internal build switch; never set CW5_LIVE_RELEASE from this candidate. Only
  after the host check and internal app regression can the iPhone build be tested.
  No automatic production publication. Keep the existing route engine and data
  fallback available through the existing build configuration.
