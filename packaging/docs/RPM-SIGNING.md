# RPM release signing

The [workflow](../../.github/workflows/rocky8-rpm.yml) uses a dedicated
GitHub Environment named `rpm-signing`. Configure it before pushing the
next [release tag](VERSIONING.md#publishing-a-release). The workflow
fails closed when the key, passphrase or fingerprint is missing or invalid.
Existing releases, including 26.12.06-1, retain their original contents.

## Maintainer setup

1. In the repository's **Settings → Environments**, create `rpm-signing`.
   Restrict deployments to release tags, restrict who can create or change
   those tags and review the tagged workflow and signing scripts. Use
   required reviewers if your release policy calls for approval. See
   [GitHub's environment controls](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).
2. Use a dedicated, passphrase-protected RSA signing key compatible with
   the oldest supported Rocky release. Keep a protected backup and a
   revocation certificate offline. Prefer a signing subkey with the
   primary secret kept offline. Record and distribute the full 40-digit
   primary fingerprint over an independent trusted channel.
3. In this environment only, set the following values. Keep the private
   material out of the checkout, shell history and CI logs.

| Setting | Type | Value |
|---|---|---|
| `RPM_GPG_PRIVATE_KEY` | Secret | ASCII-armored OpenPGP secret signing key or secret subkey export with public primary |
| `RPM_GPG_PASSPHRASE` | Secret | Nonempty, single-line passphrase |
| `RPM_GPG_FINGERPRINT` | Variable | Full primary key fingerprint without spaces |

Use the environment settings UI or an authenticated GitHub CLI on the
key custodian's machine. These commands assume an existing protected
ASCII-armored export in a private directory. Set `repo`, `keyfile` and
`fingerprint` explicitly. Check the repository and key before upload.
The CLI prompts for the passphrase when no input is redirected.

```bash
repo=CPOS-HPC/openpbs
keyfile=/secure/path/openpbs-signing-subkey.asc
fingerprint=REPLACE_WITH_FULL_PRIMARY_FINGERPRINT
gpg --show-keys --fingerprint "$keyfile"
gh secret set RPM_GPG_PASSPHRASE --repo "$repo" --env rpm-signing
gh secret set RPM_GPG_PRIVATE_KEY --repo "$repo" --env rpm-signing < "$keyfile"
gh variable set RPM_GPG_FINGERPRINT --repo "$repo" --env rpm-signing --body "$fingerprint"
```

Rotate all three settings together between runs. Retain old public keys
for historical downloads. Test the new key on a private copy of the
packages before authorizing a tag. Never upload a rehearsal private key.

## Signing and verification

- The six build jobs receive no signing material. Preparation checks all
  package hashes against the tested originals, the source and commit.
  PRs, branch pushes and manual runs use an ephemeral test key only.
- Only a new version tag can run the isolated production signing job.
  It imports the secret in a temporary GnuPG home, checks the primary
  fingerprint and uses [rpmsign](https://rpm.org/docs/4.19.x/man/rpmsign.8.html)
  with RSA/SHA-256. Each package must pass `rpmkeys -Kv` in an isolated RPM
  database containing the exported public key. Unsigned packages fail.
- Each ZIP includes nine signed binary RPMs and one signed SRPM. The
  manifest records the original `unsigned_artifact_sha256`, updated
  `artifact_sha256` and `rpm_signing_fingerprint`. The 24 standalone RPMs
  come from the same signed bytes. The inner SHA256SUMS covers the new
  package bytes and updated manifest.
- The outer `SHA256SUMS` covers the public key, guide, six ZIPs and 24
  standalone packages. Its detached signature is `SHA256SUMS.asc`.
  Six read-only VM jobs verify those bytes against the signer's primary
  fingerprint. They have no access to the signing environment. The report
  job checks the evidence against the same artifact, then produces
  `VM-REPORT.md`. Its SHA-256 is in the release notes. The report is
  generated after signing and falls outside the signed checksum list.
  Publication verifies both the report digest and the tested checksum
  list digest before creating a draft.
  Follow the release's [installation guide](../release/INSTALL.md.in)
  to check the fingerprint, detached signature, file hashes and packages.

The protected key is used only for production tag runs. To rehearse locally
with an ephemeral key, install GnuPG, rpmkeys and rpmsign, set
`GITHUB_SHA`, `GITHUB_REPOSITORY` and `GITHUB_RUN_ID` for the candidate
build, then run `python3 -B packaging/tests/test_signing.py DIST`. DIST
must contain the six unsigned ZIPs prepared from that commit. The test
creates and removes its own keyrings and output directory.
