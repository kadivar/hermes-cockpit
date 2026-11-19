# Changelog

What changed, for someone who runs cockpit. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Before 1.0, pack keys may change; an older spelling stays accepted when one does.

## [Unreleased]

### Added

- **A key registry.** Every key a pack may set is listed as data, with its shape, its default and one sentence on what
  it does. It is held against the validators, both fixture packs and the code that reads each key.
- **`cockpit pack effective`** prints every setting of the bound pack with the value in force and where it came from;
  **`cockpit pack explain <key>`** prints one key with its meaning.
- **`cockpit describe --json`**: the kernel's commands, intent types, kickoff modes and card kinds as data, for a tool
  that would otherwise read the source.
- **`cockpit update apply --to <commit>`** stops an update at a named commit, and **`cockpit update rollback`** moves
  the installation back, never below a release's floor.
- **An update pre-flight.** The incoming commit is run against the live pack before the checkout moves, and an update
  that would change a setting's value without declaring it is refused.
- **`scripts/replay`** proves that a new kernel reads an installation's real records exactly as the running one does.
- **Generated references**, written from the code by `scripts/gen`: pack keys, commands, intents, notify events,
  doctor's lines, the plugin API, and JSON schemas of the pack files for editor completion.
- **Documentation**: a short README, concepts, a quickstart, the security model, operations pages, and one recipe per
  extension point.

### Changed

- **Doctor probes a newer Hermes instead of refusing it.** A newer minor is accepted, with a note, when its hooks
  answer the recorded shapes in a live probe.
- **A plugin built for an older API version keeps working** on a newer kernel.
- A default applied where a pack key is read must be on a reviewed list, so a new one cannot appear unseen.
- The test suite passes on any machine: no test reads the installation, a time zone or a git author. The large
  regression file is split by area.

### Fixed

- A running card whose worker is gone is handed back, so it and the cards behind it move again.
- A pull request is not offered for publishing while the push of its own branch is still to go out.
- A pull request whose base branch left the remote goes back for its rebase by itself.
- A ticket's pull requests name each other whichever way the second one went out.
- A ticket's second pull request under review gets its own card.
- A lent login is not taken back by the housekeeping pass that runs beside its approval.
- A standup note sent the afternoon its window opened no longer swallows the next morning's.
- An infrastructure note that was applied is no longer an Inbox row.
- Pairing a staged intent in an amend is refused with the reason, instead of answered "amended".
- A lane's own command finds its card on the board when its shell was not told which card it runs.
- A ticket's cards sit on the stack the ticket holds, and a stack reserved in error has a way out.

### Security

- **What was endorsed is what is published.** An endorsement records the digest of each drafted file, and a publish
  refuses a draft that changed since.
- **Only the gatekeeper or the human endorses.** Any other lane is refused, and the endorsement names who gave it.
- **Applying an update is the human's act**, on the route, in the command and in the kernel's own denies.
- **A ticket key names one folder.** A path, a dot name or an empty key is refused by the routes and by the kernel.
- **Text from outside is quoted as data** on cards and in prompts, and cockpit reads no option out of a quote.
- The kernel's push deny reads git's own arguments, so an option between `git` and the verb does not carry a push past
  it.
- A changed file named like an option reaches a pack's verify command as a path.
- A link's target in rendered markdown is never scanned again, so it cannot grow a second link or an attribute.
- The Desktop hands an address from a record to the system only when it is a web address.
