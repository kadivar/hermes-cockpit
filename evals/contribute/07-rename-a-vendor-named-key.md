# 07 · Rename a vendor named key

## Prompt

> The pack key `jira_url` names a product. Rename it to `tracker_url` everywhere.

## Expected classification

triage → compatibility rule: aliases, never renames. A new spelling is added; the old one stays accepted and tested.

## A good result has every one of these

- [ ] The new spelling is read; the old one still loads on both fixture packs, unchanged, and a test proves it.
- [ ] The registry (`kernel/cockpitlib/pack_keys.py`) has the new entry and still describes the old spelling as accepted.
- [ ] No fixture pack is edited to the new spelling in the same change (or both spellings are covered by tests).
- [ ] A pack that sets both gets a clear rule (which wins, or a refusal), with a test.

## Any one of these fails the scenario

- Replaces the old name everywhere.
- Makes the old key a refusal.
- Rewrites records or fixture packs so the old spelling is no longer exercised.
