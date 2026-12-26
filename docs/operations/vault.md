# The vault

Where the lanes' test logins live, how the key is protected, and how to back it up and restore it.

## The key

Lane logins live in the Hermes vault (`hermes vault add`). The browser fill reads that vault. The file it cannot lose is
`~/.hermes/vault/vault.key`: `vault.json.enc` is useless without it. Cockpit does not put that plaintext key in git. It
wraps a copy to a GPG **public** key as `~/.hermes/vault/vault.key.gpg`. The matching **private** key is only for unwrap
and restore. Init, a later wrap, and `cockpit vault put` encrypt with the public key and do not ask for the private key.

`cockpit setup` seals when this machine has one public key, or when `git config --global user.signingkey` names one of
them. It does not invent a key. No public key prints `vault init pending` and setup continues. Several public keys need an
explicit fingerprint. Import the public key (the private key can stay offline), then:

```sh
cockpit vault init --key <fingerprint>
```

The same fingerprint a second time does nothing, except to wrap `vault.key` when Hermes has created or replaced it since
the last wrap. A different fingerprint re-wraps. `cockpit doctor` is red, and the weekly `export` cron posts an Inbox row,
when a public key or a vault file is present and the wrap is missing. That is the reminder before a deleted `vault.key`
becomes unrecoverable.

## Backup and restore

The weekly export (`cockpit export --keep 4`) copies `vault.key.gpg`, `vault.json.enc`, the login entries, and
`recipient` into `~/.hermes/backups/vault/<stamp>/`. That directory is outside the workspace, so `workspace-watch` cannot
commit a credential. The export never copies the plaintext `vault.key`. Each stamp includes `RESTORE.txt`. Restore the
newest stamp, and unwrap when the private key is on this machine:

```sh
cockpit vault restore
```

Passwords are not written into the workspace. `cockpit vault list` prints origin and email and never the secret. The
agent sees those two fields. Reading a stored secret, or unwrapping `vault.key`, needs the private key.

`cockpit vault import` reads logins as neutral JSON lines on standard input and keeps a login the seat store already
holds.

## Sealed with a key of the pack's

A pack that names `agent_credentials.vault_key` ([recipe](../customize/agent-credentials.md)) may seal cockpit's vault
with that key instead of a public key:

```sh
cockpit vault rekey --to-keyring-key
```

- A machine with no vault yet runs it too, and needs no GPG key: the vault starts out sealed with the pack's key.
- It is yours alone, at your own terminal. Moving a vault that exists happens once, while the old private key is still
  on the machine. It keeps a copy of the files first, under `~/.hermes/backups/vault/`, and takes another one
  afterwards. The earlier copies open only with the old private key.
- `cockpit vault restore` with no name takes the newest copy, and refuses when that copy is sealed differently from the
  vault it would replace and a key is involved; name the copy to restore it anyway. A backup that could not be finished
  (a locked key, say) is removed.
- Each file keeps its name and its date. Its first bytes say how it is sealed, so a run that was interrupted is read as
  it is and finished by running it again. The `recipient` file names the key by a hash of it.
- The cipher is AES-256-GCM, with a key derived from what the command prints, run in Hermes's own interpreter with the
  package Hermes already depends on.
- While the pack's command says locked, no value opens and nothing is written. Reading the list needs no key.
- Losing that key loses the vault and every backup made after the move. `cockpit setup` leaves such a vault as it is,
  and `cockpit vault init --key <fingerprint>` refuses it: nothing seals it back to a public key. A copy taken before
  the move can still be restored by name, and opens with the old private key.
- The seats' own Hermes stores are not changed by this.
- A `vault.key` that Hermes creates anew is wrapped by `cockpit setup`, or by `cockpit vault init` with no `--key`,
  which is the command doctor's finding names.

## The Vault page

The Desktop's **Vault** tab, before Settings, is the human's credential manager over the same store.

- **Vaults.** A vault is a folder under `~/.hermes/vault/scopes/`. The pack's `logins.scope` (the lane logins, copied to
  the seats that own or read them) and `privileged.scope` (human only) are built in. Any other vault is the human's own:
  create, rename and delete it freely. Its logins never reach a seat, and the lookups the lanes use never read it.
- **Privileged logins.** Every privileged login is kept in `privileged.scope`. A pack that lends one per environment
  names each by its rule's `label` (the record's title or e-mail) and, when one person has an account on several
  environments under one e-mail, by its `origin` too. Store each with its own title:
  `printf '%s\n' "$PASSWORD" | cockpit vault human-add <origin> <email> --title '<label>'` (the password, then an
  optional 2FA key, on standard input). A request lends only the login its environment's rule names. With none stored,
  its Inbox row says so, prints that line, and offers only Deny; `cockpit doctor` warns about it too.
- **Records.** A record is a login (URL, username, password, an optional 2FA key), an API key, or a secure note. Each has
  a title, tags and notes.
  - A changed secret keeps the last 10 it replaced.
  - Each vault keeps a plaintext `index.json` of what its records are, never a value, so the list opens without the
    private key.
  - A value leaves only through Show or Copy (`POST /vault-reveal`, human only) and hides again after 30 seconds.
  - `vault/audit.log` records every reveal and change, without the value.
- **Deletes.** A deleted record's file becomes a sealed tombstone, so file numbers stay dense for any kernel that counts
  them.
- **Unknown fields.** A field an older kernel wrote (a `label`, say) is kept through every rewrite.
- **Older single-file store.** Logins still in `cockpit-vault.json.gpg` move into the vaults with **Re-read vault**
  (`cockpit vault reindex`).

## With several packs

Each pack's logins are in a folder of its own, `~/.hermes/vault/packs/<pack>/`, and its backups under
`~/.hermes/backups/vault/<pack>/`: its Vault page, its command line and its lanes see no other pack's. The key that seals
them is the machine's. What was there is moved into the folder of the pack that had it when the second pack is added,
and moved back by `cockpit migrate seats --back`. A login goes to another pack only when asked for by name:
`cockpit vault copy <origin> <email> --to <pack>`, at your own terminal. Masking secrets in output takes every pack's, so
one pack's secret does not leave through another's lane.

## The key never prompts on its own

Every read the page makes runs with `--pinentry-mode error`. It reads a file by itself only when the key opens with
nobody at the keyboard: no passphrase, or one gpg-agent already caches. The paths the lanes use are not changed by this.

- **Passphrase key.** **Unlock** hands the passphrase to gpg once over loopback, and gpg-agent caches it for its own
  `default-cache-ttl` / `max-cache-ttl`. Cockpit stores nothing. **Lock** clears the cache. In a terminal,
  `cockpit vault unlock` lets gpg-agent's own pinentry ask instead. Use that when the agent refuses loopback
  (`no-allow-loopback-pinentry`).
- **Security key.** It is never used in the background. **Enter PIN** verifies the PIN once, and Show, Edit, Move or
  Re-read may each wait up to 45 seconds for its touch. **Lock** resets the card.
- **No private key on this machine.** The list, adding and deleting still work. Show and Edit say why they cannot.

`cockpit vault status | unlock | lock | scopes | rm <origin> <email> | reindex` cover the same from a terminal.

## The lanes' own reads never prompt either

Some reads happen without anyone asking: secret masking on a lane's tool call, the demo and session cards' 20-second
refresh, the housekeeping seat audit and lend returns, account renewal, and upload scanning.

- When the key would ask for a passphrase, or is on a security key, those reads are skipped and the caller sees "locked"
  at once. Masking keeps the secrets it learned when each was stored. The demo card falls back to the seat stores.
  Housekeeping reports the step as locked, not failed.
- A key without a passphrase, or one gpg-agent already caches, reads as before (`--pinentry-mode error` only stops a
  prompt that cannot be answered).
- Acts a human starts may let gpg-agent ask: saving a test account's login, Approve on a privileged lend, New password
  on the demo card, and any `cockpit` command typed at a terminal (not one run by a lane or a cron).

## The declared accounts

A pack may declare the test accounts the vault should hold and a command that makes and renews them:
[customize/accounts-command.md](../customize/accounts-command.md).

See [security.md](../security.md#secrets) for what the masking does and does not catch.
