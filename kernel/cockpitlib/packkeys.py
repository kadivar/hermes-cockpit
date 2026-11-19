# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every key a pack may set, as data: where it lives, its shape, its default and one sentence on what it does.

Nothing here checks a pack: pack.load and its validators do that, and this table only describes what they accept and
what the readers do with an absent value. A path is dotted; `*` stands for a name the pack chooses and `[]` for each
item of a list. A default is a literal, a Ref to the constant the reader itself uses (resolved on use, so this module
imports nothing), or a Key: the other pack key whose value stands in. `aliases` on an entry are the older spellings of
that key, each with an entry of its own: a pack may use either, for good.
"""

PACK, REPOS, SKILLS, EGRESS = "pack.yaml", "repos.yaml", "skills.yaml", "egress.yaml"
STAGING, HELPERS, ACCOUNTS, MIGRATE = "staging.yaml", "helpers.yaml", "accounts.yaml", "migrate.yaml"
FILES = (PACK, REPOS, SKILLS, EGRESS, STAGING, HELPERS, ACCOUNTS, MIGRATE)

# When the default stands in for what the pack wrote (`when`), as the reader decides it.
# fmt: off
ABSENT = "absent"       # only a key the pack does not name: x.get(key, DEFAULT)
NONE = "none"           # a key not named, or named with no value: `is None`
BLANK = "blank"         # not named, no value, or an empty text
FALSY = "falsy"         # any falsy value ([], "", 0, None): x.get(key) or DEFAULT
NOT_LIST = "not-list"   # anything but a list with items
# fmt: on
NOT_TEXT = "not-text"   # anything but a text with a character in it
WHENS = (ABSENT, NONE, BLANK, FALSY, NOT_LIST, NOT_TEXT)
TRUTHY = "<truthy>"     # a case's test: the other key holds any value that counts as set


class Ref:
    """A constant of a kernel module, named and not copied: "module:NAME", divided by `per` when the reader does."""

    def __init__(self, target: str, per: int = 1, item: str = ""):
        self.target, self.per, self.item = target, per, item

    def __repr__(self) -> str:
        if self.item:
            return f"Ref({self.target!r}, item={self.item!r})"
        return f"Ref({self.target!r})" if self.per == 1 else f"Ref({self.target!r}, per={self.per})"

    def value(self):
        import importlib
        module, name = self.target.split(":")
        found = getattr(importlib.import_module(f"{__package__}.{module}"), name)
        if self.item:
            return found[self.item]   # one entry of a constant that is a mapping
        return found / self.per if self.per != 1 else found


class Key:
    """Another key of the pack whose value is this key's default: a path in pack.yaml."""

    def __init__(self, path: str):
        self.path = path

    def __repr__(self) -> str:
        return f"Key({self.path!r})"


_MISSING = object()


def _k(path, kind, doc, example=_MISSING, *, file=PACK, default=_MISSING, **more) -> dict:
    entry = {"path": path, "file": file, "type": kind, "doc": doc, "aliases": ()}
    if example is not _MISSING:
        entry["example"] = example
    if default is not _MISSING:
        entry["default"] = default
        entry.setdefault("when", more.pop("when", ABSENT))
    entry.update(more)
    return entry


def _in(file, *entries) -> tuple:
    return tuple({**entry, "file": file} for entry in entries)


_SEATS = ("intake", "worker", "tester", "reviewer", "analyst", "gatekeeper", "advisor")

_TOP = (
    _k("name", "str", "The pack's name, which `pack check` prints and the pages show.", "example", required=True),
    _k("board", "str", "The Hermes kanban board every card of this pack lives on.", "example", required=True),
    _k("github_org", "str", "An accepted older spelling of forge.org: the forge organisation the pack's repos live under.", "example-org",
       required=True),
    _k("jira_url", "url", "An accepted older spelling of tracker.url: the tracker's base URL, where a ticket's link starts and whose host "
       "is a tracker host for the fence.", "https://tracker.example.test", required=True, security=True),
    _k("jira_project", "str", "An accepted older spelling of tracker.project: the tracker project key new tickets and the bump batch's "
       "ticket are made under.", "TASK", required=True),
    _k("ticket_pattern", "regex", "The shape of a ticket key, never looser than the kernel's own.", r"^TASK-[0-9]+$",
       default=Ref("pack:DEFAULT_TICKET"), when=FALSY, site="pack._ticket_pattern", security=True),
    _k("branch_prefix", "str", "The first part of a ticket's branch: <branch_prefix>/<ticket>.", "work",
       default="work", when=FALSY, site="acts.snapshot"),
    _k("commit_trailer", "str", "A text the pack keeps for its own commit messages; no kernel code reads it.", "[{ticket}]"),
    _k("base_branch", "str", "The branch a repo's work starts from and its PRs target when the repo names no base.", "main",
       default="main", when=FALSY, site="gitpush.repo_branch"),
    _k("workspace_branch", "str", "The workspace repo's own branch, which only the human writes and the records are committed on.", "main",
       default="", when=FALSY, site="pack._ticket_pattern", security=True),
    _k("human_browser_port", "int", "The debugging port of the human's own browser, which a lane reaches only on loan.", 9222, security=True),
    _k("seats", "map", "How many lanes of each kind the machine runs; the Settings page overlays the counts.",
       {"slots": 1, "intake": 1, "reviewer": 1, "analyst": 1}, required=True),
    _k("seats.slots", "int", "How many slots there are, each with a worker and a tester seat.", 1, required=True, min=0, max=8),
    _k("seats.intake", "int", "How many intake seats there are.", 1, required=True, min=1, max=8),
    _k("seats.reviewer", "int", "How many reviewer seats there are.", 1, required=True, min=1, max=8),
    _k("seats.analyst", "int", "How many analyst seats there are.", 1, required=True, min=1, max=8),
    _k("budget", "map", "The spending limits a kickoff is held against; the Settings page overlays them.", {"monthly_usd": 0}),
    _k("budget.monthly_usd", "number", "The month's spend in dollars above which new cards wait, 0 for no limit.", 200,
       default=0, when=FALSY, site="settings._base"),
    _k("budget.plan_window_max_pct", "int", "The share of the plan's usage window above which new cards wait.", 85,
       default=90, when=FALSY, site="settings._base"),
    _k("shared_chrome_hours", "int", "How many hours a loan of the human's browser lasts; the Settings page overlays it.", 4,
       default=0, when=BLANK, site="settings._base", security=True),
    _k("skills_dir", "list", "The folders the pack's skills are found in, each absolute or {pack}/<folder> for one inside the pack (a fixture pack may name @<folder>).",
       ["/srv/example/skills"], required=True, needs=True),
    _k("providers", "map", "The model providers by name, with `coding` (the human's coding tool) and optionally `chat`.", required=True),
    _k("providers.coding", "map", "The coding tool a kickoff's chat and the human's sessions start.", required=True),
    _k("providers.coding.command", "argv", "The command that starts the coding tool.", ["true"], required=True),
    _k("providers.coding.display_name", "str", "The name the pages show for the coding tool.", "Chat",
       default="Chat", when=ABSENT, site="pack._providers"),
    _k("providers.coding.transcript_glob", "path", "Where the coding tool writes a ticket's transcripts ({root}, {ticket} filled in).",
       "{root}/transcripts/{ticket}/*.jsonl"),
    _k("providers.coding.lane_transcript_glob", "path", "Where the coding tool writes a lane card's transcript; it names {card} or {card_slug}.",
       "{root}/transcripts/{card}/*.jsonl"),
    _k("providers.chat", "map", "The chat tool behind the pages' own conversations.", {"command": ["true"]}),
    _k("providers.chat.command", "argv", "The command that starts a chat.", ["true"]),
    _k("providers.chat.resume", "argv", "The command that resumes a chat session.", ["true", "{session}"], needs=True),
    _k("providers.chat.fork", "argv", "The command that forks a chat session.", ["true", "{session}"], needs=True),
    _k("providers.chat.session_glob", "path", "Where a chat session's file is found; it names {session}.", "{root}/chats/{session}.jsonl",
       needs=True),
    _k("providers.chat.display_name", "str", "The name the pages show for the chat tool.", "Chat", needs=True),
    _k("providers.chat.cwd", "path", "The folder a chat starts in ({ticket}, {wt}, {workspace} and {root} filled in).", "{workspace}",
       needs=True),
    _k("providers.chat.env", "map", "Variables a chat starts with, each a text ({PATH} is the current PATH).", {"LANG": "C.UTF-8"}, needs=True),
    _k("providers.*", "map", "A lane provider: the Hermes provider and model a role's seats run on."),
    _k("providers.*.hermes_provider", "str", "The Hermes provider a seat of this role is set to.", "example-provider", required=True),
    _k("providers.*.model", "str", "The model a seat of this role is set to.", "example-large", required=True),
    _k("roles", "map", "Which provider each role's seats run on.", required=True),
    *(_k(f"roles.{role}", "str", f"The provider the {role} seats run on: a name from providers, never coding or chat.", "judgment",
         required=True) for role in _SEATS),
    _k("slot_provider", "str", "What runs a slot's stack: none, pack (the pack's slots block) or a provider's name.", "none",
       default="pack", cases=(("seats.slots", 0, "none"),), when=ABSENT, site="pack._seats"),
    _k("finding_labels", "list", "The tags that mark a review comment as a finding (`B:`, `Q:`), which is how a comment asks for work; "
       "an empty list, like a value that is no list, means the kernel's own tags.",
       ["B", "Q"], default=Ref("prwatch:DEFAULT_TAGS"), when=NOT_LIST, site="prwatch._tag_pattern"),
    _k("agent", "map", "Where the coding tool starts and the arguments it gets.", {"home": "homes/example"}),
    _k("agent.home", "path", "The folder the coding tool starts in, absolute or inside the workspace.", "homes/example", default="", when=FALSY,
       site="pack._agent"),
    _k("agent.add_dirs", "list", "More folders the coding tool may read, each absolute or under agent.home.", ["notes"], default=[],
       when=FALSY, site="pack._agent"),
    _k("agent.args", "list", "Arguments the coding tool is started with.", ["--verbose"], default=[], when=FALSY, site="pack._agent"),
    _k("agent.cursor_hooks", "bool", "The editor's own hooks are installed too, and doctor says when they are missing.", True,
       default=False, when=ABSENT, site="pack._agent", security=True),
    _k("refused", "map", "What a lane is refused beside the kernel's own denies.", {"hosts": [], "commands": []}, security=True),
    _k("refused.hosts", "list", "Hosts no lane may reach.", ["secret.example.test"], default=[], when=FALSY, site="pack.policy", security=True),
    _k("refused.commands", "list", "Command patterns no lane may run.", [r"\bvaultctl\s+purge\b"], default=[], when=FALSY, site="pack.policy",
       security=True),
    _k("allowed", "map", "What a lane may do that the fence would otherwise ask about.", {"reads": []}, security=True),
    _k("allowed.reads", "list", "Read-only commands a lane may run where a write would be refused.", ["git status"], default=[], when=FALSY,
       site="pack.policy", security=True),
    _k("stores", "list", "The data stores a slot's baseline remembers, as the provider's snapshot lists them.", [{"name": "example-db"}]),
    _k("stores[].name", "str", "The store's name.", "example-db"),
    _k("stores[].kind", "str", "How the store is provided, in the pack's own word; no kernel code reads it.", "copy"),
    _k("stores[].present", "bool", "The store is there in the baseline.", True),
    _k("stores[].capacity", "int", "How many copies the store can hold, when the pack knows.", 1),
    _k("stores[].minimum", "int", "How many copies a slot needs before it is ready.", 1, default=0, when=FALSY, site="slots.capture_baseline"),
    _k("stores[].names", "list", "The copies the store should hold.", ["app"]),
    _k("stores[].have", "list", "The copies the baseline already has.", ["app"]),
    _k("privileged", "map", "The privileged login: which environment it is for and who may hold it.", {"environment": "lab"}, security=True),
    _k("privileged.environment", "str", "The environment a privileged login is asked for; without it no lane can ask.", "lab", default="",
       when=FALSY, site="pack.policy", security=True),
    _k("privileged.label", "str", "The vault label of the privileged account.", "example-admin", default="", when=FALSY, site="pack.policy",
       security=True),
    _k("privileged.scope", "str", "The vault scope a privileged secret is kept in.", "human", default="human", when=FALSY, site="pack.policy",
       security=True),
    _k("privileged.on_deny", "str", "What a denied privileged ask does to its card: it stays blocked, or the lane resumes and records the row.",
       "block", enum=("block", "resume"), default="block", when=FALSY, site="lend.deny", security=True),
    _k("logins", "map", "Where the test accounts' secrets are kept and which lanes read them.", {"scope": "lane"}, security=True),
    _k("logins.scope", "str", "The vault scope an ordinary login is kept in.", "lane", default="lane", when=FALSY, site="pack.policy",
       security=True),
    _k("logins.accounts", "path", "The accounts manifest, absolute or beside pack.yaml.", "accounts.yaml", security=True),
    _k("logins.shared", "list", "Logins several lanes read: each an origin, an email and the readers.", security=True),
    _k("logins.shared[].origin", "url", "The origin the shared login is for.", "https://app.example.test", security=True),
    _k("logins.shared[].email", "str", "The shared account's email, which the fence treats as a credential name.", "shared@example.test",
       security=True),
    _k("logins.shared[].readers", "list", "The seat kinds or lanes that read the shared login.", ["tester"], security=True),
    _k("notify", "map", "A command per event the human is told about ({event} and the event's own fields filled in).",
       {"standup": ["true"]}),
    _k("notify.*", "argv", "The command run when that event happens; the event's name is lowercase words.", ["true"]),
    _k("working_days", "list", "The days of the week work happens on, Monday 0 to Sunday 6: the crons and the standup window follow them.",
       [0, 1, 2, 3, 4], default=[], when=NONE, site="pack.policy"),
    _k("scratch", "path", "A folder outside the workspace a lane may write throwaway files in.", "/tmp/example-scratch", default="", when=FALSY,
       site="pack.policy", security=True),
    _k("hours", "map", "When each job runs (a whole hour or \"HH:MM\"), and the waits counted in minutes, hours or seconds.", {"standup": 11}),
    _k("hours.*", "time", "The time of the job of that name on each working day.", "09:30"),
    _k("hours.standup", "time", "When the standup note is drafted; also the start of its window when no standup_window is set.", 11,
       default=Key("standup_hour"), when=NONE, site="window.pack_standup"),
    _k("hours.standup_window", "time", "The start of the window a standup note covers.", "10:30", default=Key("hours.standup"), when=NONE,
       site="window.pack_standup"),
    _k("hours.ci_settle_minutes", "number", "How long a finished CI run must stand before the watch acts on it.", 5,
       default=Ref("ciwatch:SETTLE_MINUTES"), when=FALSY, site="ciwatch.watch"),
    _k("hours.no_ci_minutes", "number", "How long a pushed commit may have no CI run before the watch says so.", 20,
       default=Ref("ciwatch:NO_CI_MINUTES"), when=FALSY, site="ciwatch.watch"),
    _k("hours.ci_reread_minutes", "number", "How often the watch reads a commit's CI again once it has an answer.", 30),
    _k("hours.rereview_quiet_minutes", "number", "How long an answered review must be quiet before a re-review card is made.", 60,
       default=Ref("prwatch:QUIET_SECONDS", per=60), when=FALSY, site="prwatch._rereview"),
    _k("hours.pr_stale_hours", "number", "How long a watched PR may go without activity before it is called stale.", 48,
       default=Ref("prwatch:STALE_HOURS"), when=FALSY, site="prwatch.watch"),
    _k("hours.retry_seconds", "number", "How long a cron job waits before its one retry.", 5, default=0, when=FALSY, site="ops._once"),
    _k("standup_hour", "time", "The older spelling of hours.standup, read when hours names no standup time.", 11),
    _k("standup_enabled", "bool", "The daily standup note, its cron and its Inbox row: on unless the pack says false.", False,
       default=True, when=ABSENT, site="setup.standup_enabled"),
    _k("standup", "map", "How the standup note reads: its headings, the order of its sections and its chat-formatted file.",
       {"sections": {"also": ""}}),
    _k("standup.sections", "map", "The note's headings by section; a section left out keeps the kernel's heading.", {"testings": "Tested:"}),
    _k("standup.sections.testings", "str", "The standup note's heading for tickets tested for someone else; empty hides the section.", 'Tested:',
       default='Testings:', when=NONE),
    _k("standup.sections.developments", "str", "The standup note's heading for the human's own tickets with a push or a pull request; empty hides the section.", 'Built:',
       default='Developments:', when=NONE),
    _k("standup.sections.opened", "str", "The standup note's heading for the opened half of the developments; empty hides the section.", 'Opened:',
       default='Opened PRs:', when=NONE),
    _k("standup.sections.merged", "str", "The standup note's heading for the merged half of the developments; empty hides the section.", 'Landed:',
       default='Merged:', when=NONE),
    _k("standup.sections.reviews", "str", "The standup note's heading for pull requests reviewed; empty hides the section.", 'Reviewed:',
       default='PR reviews:', when=NONE),
    _k("standup.sections.bumps", "str", "The standup note's heading for dependency bump batches; empty hides the section.", 'Dependencies:',
       default='Dependency bumps:', when=NONE),
    _k("standup.sections.created", "str", "The standup note's heading for tracker tickets created; empty hides the section.", 'Tickets opened:',
       default='Tickets created:', when=NONE),
    _k("standup.sections.closed", "str", "The standup note's heading for tickets closed; empty hides the section.", 'Done:',
       default='Closed:', when=NONE),
    _k("standup.sections.also", "str", "The standup note's heading for tickets with other acts only; empty hides the section.", 'Other:',
       default='Also:', when=NONE),
    _k("standup.sections.waiting", "str", "The standup note's heading for what waits on a colleague; empty hides the section.", 'Waiting on others:',
       default='Waiting on colleagues:', when=NONE),
    _k("standup.order", "list", "The note's sections in the order they are printed; one left out is not printed.",
       ["developments", "reviews", "waiting"], default=Ref("standupnote:ORDER"), when=FALSY, site="standupnote.order"),
    _k("standup.chat_file", "str", "The file beside standup.md the chat-formatted note is written to and sent from.", "standup.chat",
       default=Ref("standupnote:CHAT_FILE"), when=FALSY, site="standupnote.chat_file"),
    _k("grooming", "list", "The acts a dependency bump needs before it leaves the bump flow: a name the human ticks, or a rule.",
       ["retarget", {"name": "push", "intent": "push-branch"}], default=[], when=FALSY, site="pack._grooming", security=True),
    _k("grooming[].name", "str", "The act's name.", "push"),
    _k("grooming[].intent", "str", "The intent type whose publishing does the act.", "push-branch"),
    _k("grooming[].field", "str", "The payload field that intent must carry.", "add_labels"),
    _k("grooming[].event", "str", "The review event that intent must carry.", "APPROVE"),
    _k("bump_sequence", "map", "The order a bump batch's acts reach the forge and the tracker, one stage at a time per PR.", security=True),
    _k("bump_sequence.stages", "list", "The stages in order, each the intent type that performs it.", [{"name": "push", "intent": "push-branch"}],
       required=True),
    _k("bump_sequence.stages[].name", "str", "The stage's name.", "push", required=True, needs=True),
    _k("bump_sequence.stages[].intent", "str", "The intent type that performs the stage.", "push-branch", required=True),
    _k("bump_sequence.stages[].field", "list", "The payload fields that make a pr-edit this stage.", ["base"]),
    _k("bump_sequence.stages[].event", "str", "The review event that makes an approval this stage.", "APPROVE"),
    _k("bump_sequence.stages[].after", "list", "The earlier stages this one waits for, one of them being enough (default: the one before).",
       ["push"], needs=True),
    _k("bump_sequence.barrier", "str", "The stage every PR of the repo's batch must pass before any later stage runs.", "push", default="",
       when=FALSY, site="pack._bump_sequence"),
    _k("advisories", "map", "The stack watch over published advisories; without the block the watch is off.", {"sources": ["osv"]}),
    _k("advisories.sources", "list", "The advisory sources read, by their registry names.", ["osv"]),
    _k("advisories.alert", "map", "Which advisories raise an alert.", {"high_days": 7}),
    _k("advisories.alert.critical", "bool", "A critical advisory alerts.", True),
    _k("advisories.alert.exploited", "bool", "An advisory known to be exploited alerts.", True),
    _k("advisories.alert.patch_scheduled", "bool", "An advisory whose patch is scheduled alerts.", True),
    _k("advisories.alert.high_days", "int", "A high advisory alerts once it is this many days old, 0 for never.", 7, min=0),
    _k("advisories.minutes", "int", "How often the advisory watch runs, in minutes.", 20, min=5, max=1440),
    _k("runtime", "str", "Where a ticket's code is checked out: worktree, which absent also means.", "worktree", enum=("", "worktree")),
    _k("slot_browser", "argv", "The command that starts a slot's browser ({slot} and the slot's ports filled in).", ["true"]),
    _k("dev_servers", "list", "The commands that start a slot's dev servers, each an argv.", [["true"]]),
    _k("records_dir", "path", "The folder inside the workspace the records live in.", "hermes", default=Ref("paths:DEFAULT_RECORDS"),
       when=NOT_TEXT, site="paths.records_name", security=True),
    _k("seat_config", "map", "What each kind of seat is given: soul, memory, skills, MCP servers, environment and Hermes settings."),
    _k("seat_config.*", "map", "The block of one seat kind, of _common (every seat) or of root (which takes a soul only)."),
    _k("seat_config.*.hermes", "map", "Hermes settings laid over the seat's config; the ones cockpit owns may not be set.",
       {"agent": {"max_turns": 120}}, open=True),
    _k("seat_config.*.soul", "path", "The seat's soul file, absolute or beside pack.yaml.", "souls/common.md"),
    _k("seat_config.*.memory_seed", "path", "The file a new seat's memory starts from.", "memory.md"),
    _k("seat_config.*.skills", "list", "Skill folders linked into the seat's own skills, each {name, path}.",
       [{"name": "house-style", "path": "seat-skills/house-style"}]),
    _k("seat_config.*.skills[].name", "str", "The skill's name in the seat.", "house-style"),
    _k("seat_config.*.skills[].path", "path", "The skill's folder, which holds SKILL.md.", "seat-skills/house-style"),
    _k("seat_config.*.mcp", "list", "The MCP servers the seat gets, by their mcp_servers names.", []),
    _k("seat_config.*.env", "map", "Plain values the seat's .env carries; a name that reads like a secret is refused.", {"REGION": "eu-1"},
       open=True),
    _k("seat_config.*.env_files", "list", "Absolute files whose lines are added to the seat's .env: where the secrets go.",
       ["/srv/example/seat.env"], security=True),
    _k("extra_plugins", "list", "Hermes plugins cockpit links beside itself.", default=[], when=NONE, site="pack._extra_plugins"),
    _k("extra_plugins[].name", "str", "The plugin's name.", "example-view"),
    _k("extra_plugins[].path", "path", "The plugin's folder, which holds plugin.yaml.", "plugins/example-view", needs=True),
    _k("extra_plugins[].where", "str", "The homes that get the plugin: root, seats, or a list of seat kinds.", "root"),
    _k("board_workdir", "path", "The folder Hermes anchors a worktree card in when the card names none; it starts with {workspace} or {root}.",
       "{workspace}"),
    _k("testflow", "map", "The test flow's rules: what a tester may never write, where a run's files go, how a review is asked for.",
       {"never_write": []}),
    _k("testflow.never_write", "list", "Patterns of \"METHOD URL\" a tester's browser may never send, beside the kernel's own.", ["/billing/"],
       default=[], when=FALSY, site="testflow.scripted_line", security=True),
    _k("testflow.run_dir", "str", "The folder name of one test run, with {n} for its number.", "run-{n:03d}",
       default=Ref("testflow:DEFAULT_RUN_DIR"), when=FALSY, site="testflow.run_pattern"),
    _k("testflow.review_mark", "str", "The words a tester's block uses to ask for the human's review of its run.", "ready for review",
       default=Ref("testflow:REVIEW_MARK"), when=FALSY, site="testflow.run_not_ready"),
    _k("testflow.send_back", "int", "The seconds a review request of an unfinished run waits before housekeeping sends it back.", 300),
    _k("testflow.test_run_posts", "str", "A Test Run report needs a Test kickoff and the human's go.", "kickoff", enum=("kickoff",),
       security=True),
    _k("testflow.attach", "str", "A Test Run results post attaches the failed rows' screenshots and videos only.", "failed", enum=("failed",)),
    _k("testflow.title", "str", "The heading a test report starts with, by which a tracker comment is known as one.", "Test report",
       default=Ref("testflow:TITLE"), when=FALSY, site="testflow.title"),
    _k("testflow.banners", "map", "The line a test report gives its verdict in, per outcome; a report is written and read back by them.",
       {"ok": "Passed", "not_ok": "Failed", "in_progress": "Running"}),
    _k("testflow.banners.ok", "str", "The verdict line of a run whose every row passed.", "Passed", default=Ref("testflow:BANNER_OK"),
       when=FALSY, site="testflow.banners"),
    _k("testflow.banners.not_ok", "str", "The verdict line of a run with a failed row.", "Failed", default=Ref("testflow:BANNER_NOT_OK"),
       when=FALSY, site="testflow.banners"),
    _k("testflow.banners.in_progress", "str", "The line of a report whose run is not finished, which is held to no row.", "Running",
       default=Ref("testflow:BANNER_IN_PROGRESS"), when=FALSY, site="testflow.banners"),
    _k("testflow.evidence_dir", "str", "The folder of a test run its screenshots and videos are kept in.", "evidence",
       default=Ref("testflow:EVIDENCE_DIR"), when=FALSY, site="testflow.evidence_dir"),
    _k("testflow.plan_file", "str", "The file of a ticket's test folder its test plan is written in.", "test-plan.md",
       default=Ref("testflow:PLAN_FILE"), when=FALSY, site="testflow.plan_file"),
    _k("testflow.results_file", "str", "The file of a test run its results table is written in.", "results.md",
       default=Ref("testflow:RESULTS_FILE"), when=FALSY, site="testflow.results_file"),
    _k("mcp_servers", "map", "The MCP servers seats may be given, by name."),
    _k("mcp_servers.*", "map", "One MCP server: a command or a url, never both."),
    _k("mcp_servers.*.command", "argv", "The command that starts the server.", ["example-mcp", "--stdio"]),
    _k("mcp_servers.*.url", "url", "The URL of a hosted server.", "https://mcp.example.test/sse", needs=True),
    _k("mcp_servers.*.env_keys", "list", "The environment names the server's command is given, filled from the seat's own environment.",
       ["DOCS_TOKEN"], security=True),
    _k("mcp_servers.*.headers_env", "map", "A header per environment name whose value fills it.", {"Authorization": "FLEET_AUTH"}, needs=True,
       open=True, security=True),
    _k("mcp_servers.*.include_tools", "list", "The only tools of the server a seat sees.", ["search"]),
    _k("mcp_servers.*.exclude_tools", "list", "Tools of the server a seat does not see.", ["delete_page"]),
    _k("slots", "map", "The runtime behind each slot: the kernel owns the binding, the pack's commands own the stack.", {"provider": "none"}),
    _k("slots.provider", "str", "Whether the pack's commands run a slot's stack.", "command", enum=("none", "command"), default="command",
       when=ABSENT, site="slots.provider_for"),
    _k("slots.max", "int", "The most slots the runtime can hold.", 3, min=0),
    _k("slots.ports", "map", "A base port per name; a slot's port is base + slot.", {"app": 8100}),
    _k("slots.ports.*", "int", "The base port of that name.", 8100, min=1),
    _k("slots.state_dir", "path", "Where a slot's state lives; it names {slot}.", "{root}/slots/{slot}"),
    _k("slots.data_dir", "path", "Where a slot's data lives; it names {slot}.", "{root}/slot-data/{slot}"),
    _k("slots.lock_wait_seconds", "int", "How long an up, reset or down waits for another holder of the slot's lock.", 2, default=0,
       when=FALSY, site="slots._lock_wait", min=0),
    _k("slots.idle_minutes", "int", "How long a slot may sit idle before the cleanup frees it.", 45, default=60, when=NONE, site="ops.slot_gc",
       min=0),
    _k("slots.gc_minutes", "int", "How often the slot cleanup runs, in minutes.", 15, min=1, max=1440),
    _k("slots.commands", "map", "The pack's command per slot verb; a verb the kernel gives no meaning runs through `cockpit slot run`."),
    _k("slots.commands.*", "map", "One verb's command."),
    _k("slots.commands.*.argv", "argv", "The command ({slot}, {ticket}, the ports and {args...} filled in).", ["bin/slot", "up", "{slot}"],
       required=True),
    _k("slots.commands.*.who", "str", "Who may run the verb.", "both", enum=("human", "lane", "both"), default="both", when=ABSENT,
       site="pack._slots", security=True),
    _k("slots.commands.*.passthrough", "bool", "The caller's own words follow the command, at {args...}.", False),
    _k("slots.exec_refuse", "list", "Patterns of an exec in a slot that are refused.", [r"\bledger\s+wipe\b"], security=True),
    _k("slots.toggles", "map", "Switches of a slot's stack, by name."),
    _k("slots.toggles.*", "map", "One switch: the three commands on, off and status.", open=True),
    _k("slots.session", "map", "Commands around a manual session on a slot.", {}),
    _k("slots.session.open", "argv", "Run when the human opens a session.", ["bin/slot", "session-open", "{slot}"]),
    _k("slots.session.close", "argv", "Run when a session closes.", ["bin/slot", "session-close", "{slot}"]),
    _k("slots.session.handoff", "argv", "Run when a session's slot is handed to a lane.", ["bin/slot", "handoff", "{slot}"]),
    _k("slots.stores", "list", "The stores a slot needs, each probed by a command."),
    _k("slots.stores[].name", "str", "The store's name.", "example-db", needs=True),
    _k("slots.stores[].probe", "argv", "The command that answers whether the store is there and what it holds.", ["bin/store", "probe"],
       needs=True),
    _k("slots.stores[].capacity", "argv", "The command that answers how many copies the store can hold.", ["bin/store", "capacity"], needs=True),
    _k("slots.stores[].minimum", "int", "How many copies a slot needs before it is ready.", 1, needs=True),
    _k("slots.stores[].names", "list", "The copies the store should hold.", ["app"], needs=True),
    _k("slots.close", "map", "How a slot's session closes.", {"human_only": True}),
    _k("slots.close.human_only", "bool", "Only a manual session is closed by the close.", True),
    _k("slots.close.keep_stack", "bool", "The slot's stack stays up for the cleanup.", True),
    _k("slots.close.keep_runs", "bool", "The ticket's tester runs are not failed by the close.", True),
    _k("slots.start_repo", "argv", "The Demo card's Start on one app ({slot}, {ticket} and {repo} filled in).",
       ["bin/slot", "start", "{slot}", "{repo}"]),
    _k("slots.session_card", "map", "The ticket pane's card while a manual session is open.", {"apps": {"app": "http://localhost:8100"}}),
    _k("slots.session_card.apps", "map", "An http(s) URL template per app name, or {url, repo}.", {"app": "http://localhost:8100"}, open=True),
    _k("slots.session_card.logins", "list", "The credential picker's rows, each {label, user}.", [{"label": "Admin", "user": "qa@example.test"}]),
    _k("slots.session_card.default", "str", "The label the picker preselects.", "Admin", needs=True),
    _k("plugins", "map", "The settings a pack gives another plugin, by that plugin's name; its own validator checks its block."),
    _k("plugins.*", "map", "One plugin's block, as its cockpit_pack.py validate returns it.", open=True),
    _k("plugins.*.card_kinds", "map", "Card kinds the plugin owns, each {title (with {ticket}), flow, role}.",
       {"release": {"title": "{ticket}: release"}}, open=True),
    _k("plugins.*.kickoff_modes", "map", "Kickoff modes the plugin adds, each {lane_kind, capacity_bucket, title_kind, preflight, text, label}.",
       {"release": {"lane_kind": "worker"}}, open=True),
    _k("plugins.*.page", "map", "The plugin's own page, as {label, path}: cockpit offers a link to it.", {"label": "Ledger", "path": "/ledger"},
       open=True),
    _k("kickoff", "map", "Which seat kind each kickoff mode starts and the checks before its card.", {"lanes": {}}),
    _k("kickoff.lanes", "map", "The seat kind per kickoff mode, replacing the mode's own.", {"test": "tester"}, open=True),
    _k("kickoff.preflight", "map", "The checks per kickoff mode before its card starts, replacing the mode's own.", {"test": []}, open=True),
    _k("kickoff.done_rows", "str", "The Inbox's done row only for a ticket the human develops.", "developed", enum=("developed",)),
    _k("helpers", "path", "The helpers file beside pack.yaml: the dev stack, tunnels and services started from one place.", "helpers.yaml"),
    _k("tracker", "map", "The tracker cockpit writes to and how it signs in.", {"kind": "connector"}, security=True),
    _k("tracker.kind", "str", "How the tracker is reached: Hermes's connector, Jira's REST API (jira; rest is accepted as another name "
       "for it), the pack's command, tickets kept in files (local), or the issues of the pack's forge (github-issues).", "jira",
       enum=("connector", "rest", "jira", "command", "local", "github-issues"),
       default=Ref("trackers:DEFAULT"), cases=(("tracker.command", TRUTHY, "command"),),
       when=FALSY, site="trackers/__init__.kind_of", security=True),
    _k("tracker.url", "url", "The tracker's base URL: a ticket's link starts here and its host is a tracker host for the fence; a pack "
       "gives it here or as jira_url.", "https://tracker.example.test", default=Key("jira_url"), when=FALSY, site="tracker._config",
       security=True, aliases=("jira_url",)),
    _k("tracker.project", "str", "The tracker project key new tickets and the bump batch's ticket are made under; a pack gives it here "
       "or as jira_project.", "TASK", default=Key("jira_project"), when=FALSY, site="tracker._config", aliases=("jira_project",)),
    _k("tracker.auth_env", "list", "The two environment names that hold the email and the API token of a REST tracker.",
       ["TRACKER_EMAIL", "TRACKER_AUTH"], security=True),
    _k("tracker.issue_type", "str", "The issue type of a ticket an intent creates without naming one.", "Task", default="Task", when=FALSY,
       site="trackers/jira.JiraTracker.create"),
    _k("tracker.command", "argv", "The pack's own tracker command ({pack} filled in), which receives each intent.", ["{pack}/bin/tracker"],
       security=True),
    _k("tracker.summary_max", "int", "The longest summary a created ticket may have.", 72, min=1),
    _k("tracker.connector", "str", "The Hermes connector a connector tracker uses.", "jira", default="jira", when=FALSY,
       site="trackers/jira.ConnectorTracker.__init__", security=True),
    _k("tracker.browse_url", "str", "A ticket's page as a template with {key} or {number} (the number the key ends with), and {url} "
       "(tracker.url) or {project} (the key's project) where they go; <url>/browse/<key> when unset, and the issue's own page for "
       "tracker.kind github-issues.", "{url}/issues/{key}", default=Ref("trackers.base:BROWSE_URL"), when=FALSY, site="trackers/base.link"),
    _k("tracker.reads", "list", "The read actions a tracker command answers besides summary (comments, me, status): the comment watch and "
       "the standup note's statuses use them; one not named is never run.", ["comments", "me", "status"], needs=True, security=True),
    _k("tracker.local", "map", "The file-backed tracker's own settings, for tracker.kind local.", {"root": "/srv/tracker"}),
    _k("tracker.local.root", "str", "The folder the local tracker keeps its tickets in; tracker/ in the records folder when unset.",
       "/srv/tracker", security=True),
    _k("tracker.local.statuses", "list", "The local tracker's statuses, the first a new ticket's.", ["To Do", "Doing", "Done"],
       default=Ref("trackers.local:STATUSES"), when=FALSY, site="trackers/local.LocalTracker.__init__"),
    _k("tracker.local.transitions", "map", "The statuses each status of the local tracker may move to; any may follow any when unset.",
       {"To Do": ["In Progress"], "In Progress": ["Done"]}, open=True),
    _k("tracker.repo", "str", "For tracker.kind github-issues, the repo of repos.yaml whose issues are the tickets (<project>-<n> is "
       "issue n); the first repo when unset.", "api", needs=True),
    _k("tracker.status_labels", "map", "For tracker.kind github-issues, the statuses beside Open and Closed, each with the label that "
       "carries it, in the order they are looked for.", {"In Progress": "in progress", "Done": "done"}, open=True, needs=True),
    _k("tracker.closed_statuses", "list", "For tracker.kind github-issues, the statuses of tracker.status_labels that a closed issue "
       "has; the others are an open issue's.", ["Done"], needs=True),
    _k("forge", "map", "Who the human is on the forge and how reviews and bumps are handled there.", {"human_login": "example-dev"}),
    _k("forge.kind", "str", "Which forge the pack publishes to.", "github", enum=("github", "local"), default=Ref("forges:DEFAULT"), when=FALSY,
       site="forges/__init__.kind_of", security=True),
    _k("forge.host", "str", "The forge's own host, for a GitHub Enterprise server: pages, `gh` and the fence use it.", "github.example.test",
       default=Ref("forges.github:HOST"), when=FALSY, site="forges/github.GitHubForge.__init__", security=True),
    _k("forge.local", "map", "The file-backed forge's own settings, for forge.kind local.", {"root": "/srv/forge"}),
    _k("forge.local.root", "str", "The folder the local forge keeps its pull requests and bare repositories in; forge/ in the records folder "
       "when unset.", "/srv/forge", security=True),
    _k("forge.org", "str", "The forge organisation the pack's repos live under; a pack gives it here or as github_org.", "example-org",
       default=Key("github_org"), when=FALSY, site="forges/github.GitHubForge.__init__", aliases=("github_org",)),
    _k("forge.human_login", "str", "The human's login on the forge: their PRs and comments are theirs.", "example-dev", default="", when=FALSY,
       site="forges/github.GitHubForge.__init__"),
    _k("forge.human_emails", "list", "The human's own author addresses besides the checkout's: a push with commits by them is not foreign.",
       ["dev@example.test"], security=True),
    _k("forge.bots", "list", "Logins whose comments are a bot's, counted only when they carry a mention tag.", ["example-ci-bot"]),
    _k("forge.mention_tags", "list", "Texts that make a bot's comment one addressed to the human.", ["@example-dev"]),
    _k("forge.review_labels", "map", "The labels each review verdict sets on the PR.", {"APPROVE": {"add": ["approved"], "remove": []}}),
    _k("forge.review_labels.*", "map", "One verdict (REQUEST_CHANGES, COMMENT or APPROVE): the labels to add and to remove.", open=True),
    _k("forge.ready_labels", "list", "Label names the pack keeps for PRs ready for review; no kernel code reads them.", ["needs review"]),
    _k("forge.bump_batch", "str", "The ticket key a batch of dependency bumps is under ({project}, {week}, {month}, {date} filled in).",
       "{project}-DEPS-{week}", default="{project}-BUMPS", when=FALSY, site="kickoff.batch_key"),
    _k("forge.skip_outdated", "bool", "A review thread on outdated code counts as closed.", True),
    _k("forge.rereview_at_once", "bool", "A re-review card is made at once when every thread is resolved or the review is asked again.", True),
    _k("forge.discover_prs", "bool", "The watch also finds the human's PRs it was never told about.", True),
    _k("forge.bumps_shipped_only", "bool", "The bump scan reads only the repos that ship.", True),
    _k("forge.bump_push_prefix", "str", "The branch prefix of a bump PR's own branch, which a bump push may write.", "dependabot/",
       security=True),
    _k("forge.rereview_job", "str", "The \"Your job\" text of a re-review card, for a pack with its own review skills.",
       "Review {repo}#{number} again from {since} to {head}.", default=Ref("prwatch:REREVIEW_JOB"), when=FALSY, site="prwatch._rereview"),
    _k("forge.tagged_comments_only", "bool", "A plain comment asks for work only when it carries a finding tag or a suggestion.", True),
    _k("outbox", "map", "How intents are held, swept and published.", {"auto": []}, security=True),
    _k("outbox.auto", "list", "Scopes whose cards' intents publish with no click, each {scope, types}.",
       [{"scope": "release", "types": ["pr-comment"]}], security=True),
    _k("outbox.auto[].scope", "str", "The scope a card was started in.", "release", needs=True, security=True),
    _k("outbox.auto[].types", "list", "The intent types that publish by themselves in that scope.", ["pr-comment"], needs=True, security=True),
    _k("outbox.amend_on_treat", "bool", "New comments amend the open intents of a PR being treated.", False, default=True, when=ABSENT,
       site="acts.treat_pr", security=True),
    _k("outbox.ci_rework_chain", "bool", "A CI rework card is followed by a tester and a reviewer card.", False, security=True),
    _k("outbox.comment_card", "bool", "A hold or a send back comments the card that wrote the intent.", True, security=True),
    _k("outbox.missing_skill", "str", "What happens to an intent written without its skill: it waits for the lane, or goes back with a card.",
       "hold", enum=("hold", "rework"), security=True),
    _k("outbox.ci_override", "bool", "The human may approve despite red or missing CI, with a reason, on one approval.", False,
       default=True, when=NONE, site="outbox.ci_override_allowed", security=True),
    _k("outbox.supersede_reviews", "bool", "A lane's new review of a PR drops its older review that is not on the forge yet.", True,
       security=True),
    _k("outbox.sweep_passes", "int", "How many gatekeeper sweeps may end without deciding an intent before it becomes an Inbox row.", 3,
       min=1, max=10, default=Ref("gate:SWEEP_PASSES"), when=FALSY, site="gate.sweep_passes", security=True),
    _k("watchers", "map", "Limits and filters of the watch jobs.", {"limits": {}}),
    _k("watchers.limits", "map", "How long each job may go without a successful run before health says so."),
    _k("watchers.limits.*", "map", "One job's limit."),
    _k("watchers.limits.*.stale_minutes", "int", "The minutes that job may go without a successful run.", 90, min=1, required=True),
    _k("watchers.base", "map", "The base-branch watch.", {"noise": []}),
    _k("watchers.base.noise", "list", "Globs of changed files the base watch leaves out, beside the kernel's own.", ["docs/*.md"]),
    _k("watchers.ci", "map", "The CI watch.", {"failed_states": []}),
    _k("watchers.ci.failed_states", "list", "CI conclusions that count as failed, beside the kernel's own.", ["cancelled"]),
    _k("watchers.ci.card_per_attempt", "bool", "A rerun that fails after a finished diagnosis gets its own card.", True),
    _k("perf", "map", "The performance sync.", {"command": ["true"]}),
    _k("perf.command", "argv", "The command the perf-sync job runs.", ["bin/perf", "{record}"], required=True),
    _k("export", "map", "The weekly export of the records.", {"keep": 4}),
    _k("export.commands", "list", "Commands run for an export, each an argv.", [["bin/archive", "{records}"]]),
    _k("export.keep", "int", "How many backups are kept.", 3, min=1, default=4, when=FALSY, site="ops.export_keep"),
    _k("environments", "list", "The environments a test can run against.", [{"name": "local", "slot": True}]),
    _k("environments[].name", "str", "The environment's lowercase name.", "local"),
    _k("environments[].origins", "map", "An http(s) origin per name.", {"app": "https://app.example.test"}, open=True, security=True),
    _k("environments[].slot", "bool", "A test there needs a slot.", True, default=False, when=ABSENT, site="pack._environments"),
    _k("capacity", "map", "The rules a kickoff is counted against.", {"test_needs_slot": False}),
    _k("capacity.test_needs_slot", "bool", "A test card needs a free slot.", False, default=True, when=ABSENT, site="capacity.caps_for"),
    _k("capacity.audit_blocks_tests", "bool", "An open finding of the vault audit holds new test cards.", True),
    _k("capacity.waiting_holds_seat", "bool", "A card blocked on the human keeps its seat.", False, default=True, when=NONE,
       site="capacity.caps_for"),
    _k("prompts", "map", "Named prompt files, absolute or beside pack.yaml; a missing file is doctor's red line.", {"handover": "prompts/plan.md"}),
    _k("prompts.*", "path", "The file of that prompt.", "prompts/plan.md"),
    _k("advisor", "map", "The advisor a worker consults at checkpoints."),
    _k("advisor.command", "argv", "The command that asks the advisor ({profile}, {query_file}, {checkpoint}, {ticket} filled in).",
       ["bin/advise", "{query_file}"], default=Ref("advise:DEFAULT_COMMAND"), when=FALSY, site="advise._run"),
    _k("advisor.prompt", "path", "The advisor's prompt file, absolute or beside pack.yaml.", "prompts/advisor.md"),
    _k("advisor.max_calls", "int", "How many times one card may ask the advisor, unlimited when unset.", 3, min=1, default=0, when=FALSY,
       site="advise.advise"),
    _k("advisor.checkpoints", "map", "Each checkpoint and the answers it may give.", {"C0": {"answers": ["APPROVED", "DEVIATES"]}},
       required=True, open=True),
    _k("advisor.report_line", "regex", "The line a worker's finishing report must carry.", r"^Advisor: \w+", security=True),
    _k("advisor.in_tool", "bool", "The advisor runs inside the coding tool, so the report line is what proves it was asked.", False,
       needs=True, security=True),
    _k("advisor.report_on", "list", "The card kinds whose finishing report must carry the advisor's line.", ["work"], security=True),
    _k("awake", "map", "Keeping the machine awake while cards run.", {"command": ["true"]}),
    _k("awake.command", "argv", "The command housekeeping runs while there is work.", ["bin/stay-up"], required=True),
    _k("ide", "map", "How the human's IDE is opened.", {}),
    _k("ide.command", "argv", "Opens the IDE on a ticket ({ticket}); a relative first word is a file in the pack folder.",
       ["bin/ide", "{ticket}"]),
    _k("ide.file_command", "argv", "Opens one file ({path}).", ["bin/ide", "--file", "{path}"]),
    _k("desktop", "map", "What the Desktop pages do on this machine.", {"overrides": []}),
    _k("desktop.overrides", "list", "The Desktop fixes this machine needs, by name.", ["opaque-window"], default=[], when=FALSY,
       site="pack._desktop"),
    _k("desktop.mermaid_url", "url", "The https URL the diagram frame loads the mermaid module from; without it a diagram shows its source.",
       "https://cdn.example.test/mermaid.esm.min.mjs"),
    _k("desktop.live_jobs", "int", "How many of the newest jobs Live's \"all\" stream merges.", 20, min=1),
    _k("desktop.done_recent_hours", "int", "How long the Board's Done keeps a ticket in view, in hours.", 48, min=1, max=720, default=24,
       when=FALSY, site="boardview.board"),
    _k("desktop.hints", "map", "Help texts of the pages that name a team's way of working, each replaceable by the pack's own words.",
       {"review": "The reviewer reviews each pull request and writes one review intent for you to publish."}),
    _k("desktop.hints.bumps_tab", "str", "The label of the kickoff form's tab for dependency bumps.", "Bumps → reviewer",
       default=Ref("pack:DESKTOP_HINTS", item="bumps_tab"), when=FALSY),
    _k("desktop.hints.review", "str", "What the kickoff form says a PR review does.",
       "The reviewer reviews each pull request and writes one review intent for you to publish.",
       default=Ref("pack:DESKTOP_HINTS", item="review"), when=FALSY),
    _k("desktop.hints.bumps", "str", "What the kickoff form says a bumps kickoff does.",
       "Tick the repos; every write comes back here for you to publish.", default=Ref("pack:DESKTOP_HINTS", item="bumps"), when=FALSY),
    _k("desktop.hints.rereview", "str", "What the Inbox says a re-review does, after \"Re-review does\".",
       "the reviewer reviews what changed since your review and writes one review intent",
       default=Ref("pack:DESKTOP_HINTS", item="rereview"), when=FALSY),
    _k("desktop.hints.bumps_start", "str", "What the Inbox says under a repo's open bump pull requests before a batch is started.",
       "Nothing has started. Pick the batch and Start.", default=Ref("pack:DESKTOP_HINTS", item="bumps_start"), when=FALSY),
    _k("desktop.diff_held_suffix", "str", "The end of a branch name the diff pane takes off to find the remote branch, for a repo that "
       "names no branch_suffix_when_held; empty for none.", "-held", default=Ref("diffs:LEGACY_HELD_SUFFIX"), when=NONE),
    _k("board_done_days", "int", "How many days a finished ticket's done cards stay on the Board.", 5, min=0, max=30,
       default=Ref("boardview:DONE_DAYS"), when=NONE, site="boardview.done_days"),
    _k("asks", "map", "The pack's own approvals in the Inbox, by name."),
    _k("asks.*", "map", "One approval: a lane's block that starts with the mark gets an Approve button."),
    _k("asks.*.mark", "str", "The words a lane's block starts with.", "Deploy request:", needs=True, required=True),
    _k("asks.*.label", "str", "The button's label.", "Approve the deploy", needs=True),
    _k("asks.*.command", "argv", "Run as the human on Approve ({pack}, {lane}, {card}, {ticket} filled in); its output resumes the card.",
       ["{pack}/bin/deploy", "{ticket}"], needs=True, required=True, security=True),
    _k("asks.*.deny", "str", "The answer the card gets on Deny.", "Not now.", needs=True),
    _k("protected_branches", "list", "Branches only the human writes, in every repo that has them.", ["release"], default=[], when=NONE,
       site="pack._protected_branches", security=True),
    _k("lanes", "map", "How cards are placed on lanes.", {"by_slot": True}),
    _k("lanes.by_slot", "bool", "A worker or tester card of a ticket that holds a slot goes to that slot's seat.", True, default=False,
       when=ABSENT, site="pack._lanes"),
    _k("lanes.browser_session", "bool", "A lane's browser names its own session, kept under the seat.", True, default=False, when=ABSENT,
       site="pack._lanes", security=True),
    _k("demo_login_origins", "list", "The staging.yaml origin names a demo login looks in for the account's password, in order.", ["app"],
       security=True),
    _k("worktree_gc", "map", "The daily pass over stale worktrees; the Settings page overlays it.", {"enabled": True, "days": 14}),
    _k("worktree_gc.enabled", "bool", "The pass runs.", True, default=False, when=ABSENT, site="settings._worktree_gc_base"),
    _k("worktree_gc.days", "int", "How many days a worktree must be untouched before the pass removes it.", 30, min=1, max=365,
       default=Ref("cleanup:DEFAULT_DAYS"), when=FALSY, site="settings._worktree_gc_base"),
)

_REPOS = _in(
    REPOS,
    _k("repos", "list", "The repos a ticket may check out.", required=True),
    _k("repos[].name", "str", "The repo's name on the forge and in a card.", "api"),
    _k("repos[].path", "path", "The repo's own checkout, absolute or under the root.", "repos/api"),
    _k("repos[].label", "str", "The repo's short name, which a plugin may name it by.", "API"),
    _k("repos[].base", "str", "The branch the repo's work starts from and its PRs target.", "main", default=Key("base_branch"), when=FALSY,
       site="gitpush.repo_branch", security=True),
    _k("repos[].skills", "list", "Skills a card on this repo loads.", ["cockpit:outbox"]),
    _k("repos[].gates", "list", "The repo's test commands, run from the workspace by `cockpit gate`.", ["true"], security=True),
    _k("repos[].verify", "list", "Commands run on a pushed range ({base}, {sha}, {files}, {worktree}, {pack} filled in), each an argv.",
       [["{pack}/bin/lint", "{files}"]], security=True),
    _k("repos[].failures", "list", "Patterns that pick the failing tests out of a gate's log.", [r"^FAIL (\S+)"], security=True),
    _k("repos[].copy", "list", "Paths inside the repo copied into a new worktree.", [".env.sample"]),
    _k("repos[].hooks_path", "path", "The repo's git hooks folder, set on a new worktree.", ".githooks"),
    _k("repos[].worktree_files", "list", "Files put into a new worktree, each {source beside the pack, target in the checkout}."),
    _k("repos[].worktree_files[].source", "path", "The file beside the pack.", "files/api.env"),
    _k("repos[].worktree_files[].target", "path", "Where it goes in the checkout.", ".env.worktree"),
    _k("repos[].after_add", "list", "Commands run in a new worktree, each an argv.", [["sh", "-c", "true"]]),
    _k("repos[].branch_suffix_when_held", "str", "The suffix a ticket's branch gets when another worktree already holds the branch.", "-lane"),
    _k("repos[].shipped", "bool", "The repo ships to customers, so its advisories are read.", False, default=True, when=ABSENT,
       site="pack.shipped"),
    _k("repos[].watched", "bool", "The base scan and the bump scan read the repo.", False, default=True, when=ABSENT, site="pack.watched"),
    _k("repos[].bumps", "bool", "The bump scan reads the repo (default: as watched says).", False),
    _k("repos[].watch_base", "str", "The branch the base watch reads (default: the repo's base).", "main"),
)

_SKILLS = _in(
    SKILLS,
    _k("router", "path", "The skill router file the coding tool is pointed at, absolute, beside the pack, or under agent.home.", "router.md"),
    _k("kickoff", "map", "The skills a kickoff of each mode loads.", required=True),
    _k("kickoff.*", "list", "The skills of that mode's card.", ["cockpit:outbox"]),
    _k("intent", "map", "The skills an intent of each type must have been written with.", required=True, security=True),
    _k("intent.*", "list", "The skills that type needs; a list inside the list accepts any one of several.", [], security=True),
    _k("cards", "map", "What each card kind is given.", {"skills": {}}),
    _k("cards.skills", "map", "The skills per card kind.", {}),
    _k("cards.skills.*", "list", "The skills a card of that kind loads.", ["cockpit:outbox"]),
    _k("cards.titles", "map", "The title template per card kind.", {}),
    _k("cards.titles.*", "str", "The title, which starts with {ticket} ({repo}, {sha}, {change} filled in).", "{ticket}: analysis"),
    _k("cards.body", "path", "The card body template, absolute or beside pack.yaml.", "cards/body.md"),
    _k("cards.decompose", "list", "The chain of card kinds per repo a decomposed ticket gets, starting with work.", ["work", "test", "review"],
       default=Ref("decompose:DEFAULT_CHAIN"), when=FALSY, site="decompose.chain"),
    _k("cards.analyst", "map", "The body text per analyst card kind (base, ci, advisory).", {"ci": "Read {url} for {ticket}."}, open=True),
)

_EGRESS = _in(
    EGRESS,
    _k("terminal_deny", "list", "Command patterns no lane may run.", [r"\bvaultctl\s+purge\b"], security=True),
    _k("production_hosts", "list", "Host patterns the tool hook blocks; doctor fails when the list is empty.", [r"app\.example\.test"],
       security=True),
    _k("no_production_hosts", "bool", "True when the project has no production at all, so doctor accepts an empty production_hosts.",
       False, security=True),
    _k("sacred", "list", "Path patterns no lane may write.", [r"/release/"], security=True),
    _k("infra_paths", "list", "Path patterns of infrastructure a lane may not write.", [r"/deploy/"], security=True),
    _k("destructive_http", "list", "Origin patterns where a destructive HTTP method is refused.", [r"staging\.example\.test"], security=True),
    _k("mcp_allow", "list", "The MCP tools that may write, as mcp__<server>__<tool>.", ["mcp__ledger__create_note"], security=True),
    _k("local_domains", "list", "Host patterns that are this machine's own.", [r"\.example\.internal\b"], security=True),
    _k("deny_tools", "list", "Tool names no lane may call.", ["browser_cdp"], security=True),
    _k("host_probes", "map", "Commands doctor runs through the fence to prove it.", {"refused": [], "allowed": []}, security=True),
    _k("host_probes.refused", "list", "Commands the fence must refuse.", ["curl https://app.example.test/login"], security=True),
    _k("host_probes.allowed", "list", "Commands the fence must allow.", ["git status"], security=True),
    _k("role_deny", "map", "Command patterns refused to one seat kind.", {}, security=True),
    _k("role_deny.*", "list", "The patterns refused to that seat kind.", [r"\bvaultctl\s+read\b"], security=True),
    _k("write_roots", "map", "Folders a seat kind may write beside its own.", {}, security=True),
    _k("write_roots.*", "list", "The folders, each absolute or starting at {workspace} or {root}.", ["{workspace}/evidence"], security=True),
    _k("git_deny", "map", "Git verbs a seat kind may not run.", {}, security=True),
    _k("git_deny.*", "list", "The verbs, each with the flags that make it a move.", ["commit", "checkout -b"], needs=True, security=True),
)

_STAGING = _in(
    STAGING,
    _k("origins", "map", "The staging origins the lanes open, by name; doctor warns when none has a URL.",
       {"app": "https://app.example.test"}, security=True),
    _k("origins.*", "url", "The origin of that name.", "https://app.example.test", security=True),
)

_HELPERS = _in(
    HELPERS,
    _k("groups", "map", "Groups of helpers, each with one status command."),
    _k("groups.*", "map", "One group."),
    _k("groups.*.label", "str", "The group's label on the page (default: its name).", "Stack"),
    _k("groups.*.status", "map", "The command that reports every helper of the group, as {argv, parse} or a bare argv.",
       {"argv": ["{pack}/bin/helper", "status"]}, open=True),
    _k("helpers", "map", "The helpers by name."),
    _k("helpers.*", "map", "One helper: an argv with verbs, or a composite of others."),
    _k("helpers.*.label", "str", "The helper's label on the page (default: its name).", "Message queue"),
    _k("helpers.*.group", "str", "The group whose status reports the helper.", "stack", default="", when=FALSY, site="helpers._helper"),
    _k("helpers.*.argv", "argv", "The command template ({pack}, {workspace}, {root}, {records}, {verb}, {choice}, {helper} filled in).",
       ["{pack}/bin/helper", "{verb}", "queue"]),
    _k("helpers.*.verbs", "list", "The verbs the helper answers.", ["start", "stop", "restart"], default=["start", "stop"], when=ABSENT,
       site="helpers._helper"),
    _k("helpers.*.depends_on", "list", "Helpers started first, in order.", [], default=[], when=ABSENT, site="helpers._helper"),
    _k("helpers.*.composite", "list", "The helpers this one stands for.", ["queue"], needs=True, default=[], when=ABSENT,
       site="helpers._helper"),
    _k("helpers.*.options", "list", "The choices of a verb whose argv takes {choice}: a list, or a command that prints them.", ["small"],
       open=True),
    _k("helpers.*.who", "str", "Who may run the helper.", "human", enum=("human", "lane", "both"), default="human", when=ABSENT,
       site="helpers._helper", security=True),
    _k("helpers.*.warn", "str", "A warning the page shows before the helper runs.", "Takes a few minutes.", default="", when=FALSY,
       site="helpers._helper"),
    _k("helpers.*.self", "bool", "The helper is the stack cockpit itself runs on.", True, default=False, when=FALSY, site="helpers._helper"),
    _k("helpers.*.status_names", "list", "The names the group's status reports the helper under (default: its own name).", ["queue local"]),
)

_ACCOUNTS = _in(
    ACCOUNTS,
    _k("command", "argv", "The pack's command that makes, renews and checks an account.", ["bin/accounts"], default=[], when=NONE,
       site="accounts.manifest", security=True),
    _k("verify_command", "bool", "A verify also asks the command to check each account.", True, default=False, when=FALSY,
       site="accounts.manifest", security=True),
    _k("accounts", "list", "The test accounts the vault should hold.", default=[], when=NONE, site="accounts.manifest", security=True),
    _k("accounts[].origin", "url", "The origin the account signs in at.", "https://app.example.test", required=True, security=True),
    _k("accounts[].identifier", "str", "The account's login name.", "qa-one@example.test", required=True, security=True),
    _k("accounts[].owner", "str", "The one lane that holds the account.", "tester-1", security=True),
    _k("accounts[].readers", "list", "The seat kinds or lanes that read the account, when it has no owner.", ["reviewer"], needs=True,
       security=True),
    _k("accounts[].totp", "bool", "The account needs a one-time-code secret.", True, security=True),
    _k("accounts[].renew_days", "int", "How many days the account's password stands before it is renewed, 0 for never.", 30, default=0,
       when=FALSY, site="accounts.rows", security=True),
)

_MIGRATE = _in(
    MIGRATE,
    _k("legacy", "map", "What an earlier pipeline left on the machine.", {}),
    _k("legacy.profiles", "map", "Hermes profiles of the earlier pipeline.", {"replace": [], "remove": []}),
    _k("legacy.profiles.replace", "list", "Profiles cockpit's seats replace.", ["old-worker"]),
    _k("legacy.profiles.remove", "list", "Profiles removed.", ["old-helper"]),
    _k("legacy.plugins", "map", "Hermes plugins of the earlier pipeline.", {"disable": [], "keep": []}),
    _k("legacy.plugins.disable", "list", "Plugins turned off.", ["old-board"]),
    _k("legacy.plugins.keep", "list", "Plugins kept, each attached by extra_plugins.", []),
    _k("legacy.crons", "map", "Cron jobs of the earlier pipeline.", {"retire": [], "replace": []}),
    _k("legacy.crons.retire", "list", "Jobs removed.", ["old-digest"]),
    _k("legacy.crons.replace", "list", "Jobs cockpit's own replace.", ["old-watch"]),
    _k("legacy.shell_hooks", "list", "Shell hooks of the earlier pipeline to remove, each {event, command}.",
       [{"event": "pre_tool_call", "command": "old-hook"}]),
    _k("legacy.shell_hooks[].event", "str", "The hook's event.", "pre_tool_call"),
    _k("legacy.shell_hooks[].command", "str", "The hook's command.", "old-hook"),
    _k("legacy.editor_hooks", "list", "Editor hooks of the earlier pipeline.", ["old-editor-hook"]),
    _k("legacy.root", "map", "What is taken out of the root home.", {}),
    _k("legacy.root.soul_blocks", "list", "Blocks cut from the root soul, each {start, end}.", [{"start": "<!-- old -->", "end": "<!-- /old -->"}]),
    _k("legacy.root.soul_blocks[].start", "str", "The block's first line.", "<!-- old -->"),
    _k("legacy.root.soul_blocks[].end", "str", "The block's last line.", "<!-- /old -->"),
    _k("legacy.root.env_drop", "list", "Environment names dropped from the root .env.", ["OLD_MODE"]),
    _k("legacy.root.config_drop", "list", "Config keys dropped from the root config.", ["old_section"]),
    _k("records", "map", "Where the earlier records go.", {"map": []}),
    _k("records.map", "list", "Moves inside the workspace, each {from, to, kind}.", [{"from": "old/qa", "to": "hermes/qa"}]),
    _k("records.map[].from", "path", "The earlier place, relative to the workspace.", "old/qa"),
    _k("records.map[].to", "path", "The new place, relative to the workspace.", "hermes/qa"),
    _k("records.map[].kind", "str", "What is moved.", "dir", enum=("dir", "file", "intents"), default="dir", when=ABSENT,
       site="migration.load_spec"),
    _k("records.watch_id_prefixes", "map", "How an earlier pipeline wrote a comment id in a watch record: its prefix, and which of "
       "inline:, issue: or review: it stands for; an empty map means no such record is left.", {"rc": "inline:"},
       default=Ref("prwatch:LEGACY_IDS"), when=NONE, open=True),
    _k("board", "map", "How the earlier board's cards are read.", {}),
    _k("board.flows", "list", "The flow a card title means, each {pattern, flow}.", [{"pattern": "^Review", "flow": "review"}]),
    _k("board.flows[].pattern", "regex", "The title pattern.", "^Review"),
    _k("board.flows[].flow", "str", "The flow.", "review"),
    _k("board.rewrite", "list", "Title rewrites, each {pattern, replace}.", [{"pattern": "^old: ", "replace": ""}]),
    _k("board.rewrite[].pattern", "regex", "The title pattern.", "^old: "),
    _k("board.rewrite[].replace", "str", "What replaces it.", ""),
    _k("slots", "map", "The earlier slot bindings.", {"bindings": []}),
    _k("slots.bindings", "list", "Files that say who holds a slot, each {from (with {n}), to, format}.",
       [{"from": "old/slot-{n}.owner", "to": "owner", "format": "text"}]),
    _k("slots.bindings[].from", "path", "The earlier file; it names {n}.", "old/slot-{n}.owner"),
    _k("slots.bindings[].to", "str", "What the file tells.", "owner", enum=("ticket", "owner")),
    _k("slots.bindings[].format", "str", "How the file is read.", "text"),
    _k("exporters", "map", "The adopter's own commands that hand over what cockpit cannot read.", {}, security=True),
    _k("exporters.vault", "map", "The export of the earlier secrets, as {argv, count_argv}.", security=True),
    _k("exporters.vault.argv", "argv", "Prints the secrets.", ["bin/export-vault"], security=True),
    _k("exporters.vault.count_argv", "argv", "Prints how many there are.", ["bin/export-vault", "--count"], security=True),
    _k("exporters.extra", "list", "Further exports, each {name, argv}.", [{"name": "notes", "argv": ["bin/export-notes"]}]),
    _k("exporters.extra[].name", "str", "The export's name.", "notes"),
    _k("exporters.extra[].argv", "argv", "The export's command.", ["bin/export-notes"]),
)

ENTRIES = (*_TOP, *_REPOS, *_SKILLS, *_EGRESS, *_STAGING, *_HELPERS, *_ACCOUNTS, *_MIGRATE)
_BY_KEY = {(entry["file"], entry["path"]): entry for entry in ENTRIES}
_SPELLED = {(entry["file"], alias): entry for entry in ENTRIES for alias in entry["aliases"]}


def entries(file: str = "") -> tuple:
    """Every entry, or those of one file, in the order they are written here."""
    return tuple(entry for entry in ENTRIES if not file or entry["file"] == file)


def label(entry) -> str:
    """How a key is named outside its file: bare for pack.yaml, <file>:<path> for a companion file."""
    return entry["path"] if entry["file"] == PACK else f"{entry['file']}:{entry['path']}"


def spelling_of(name: str):
    """The entry a key is an older spelling of, or None for a key that is no alias."""
    return _SPELLED.get(split(name))


def split(name: str) -> tuple:
    """(file, path) of a key as label() writes it."""
    file, _, path = str(name).partition(":")
    return (file, path) if path and file in FILES else (PACK, str(name))


def segments(path: str) -> list:
    """A path's parts: names, `*` and `[]`, so a.b[].c is a, b, [], c; a list index reads as `[]`."""
    import re
    return ["[]" if part.startswith("[") else part for part in re.findall(r"\[\d*\]|[^.\[\]]+", str(path))]


def pattern_of(path: str) -> str:
    """The registry path a concrete one may stand for by its lists alone: repos[2].base is repos[].base."""
    import re
    return re.sub(r"\[\d+\]", "[]", str(path))


def find(name: str):
    """The entry a key names, or None: the path as written, a list index dropped, or a pack's own name under `*`."""
    file, path = split(name)
    path = pattern_of(path)
    if (file, path) in _BY_KEY:
        return _BY_KEY[(file, path)]
    want = segments(path)
    best = None
    for entry in ENTRIES:
        have = segments(entry["path"])
        if entry["file"] != file or len(have) != len(want) or "*" not in have:
            continue
        if all(mine in ("*", theirs) for mine, theirs in zip(have, want)):
            if best is None or have.count("*") < segments(best["path"]).count("*"):
                best = entry
    return best


def default_of(entry, lookup=None):
    """The value that stands in for an unset key: the literal, the reader's own constant, or the other key's value
    (lookup(path) answers that; without it a Key stays a Key). A case whose other key matches wins."""
    for path, test, value in (entry.get("cases") or ()) if lookup else ():
        other = lookup(path)
        if bool(other) if test == TRUTHY else (other == test and isinstance(other, bool) == isinstance(test, bool)):
            return value
    default = entry.get("default")
    if isinstance(default, Ref):
        value = default.value()
        return list(value) if isinstance(value, tuple) else value
    if isinstance(default, Key):
        return lookup(default.path) if lookup else default
    return default


def defaulted(entry, present: bool, value) -> bool:
    """True when the default stands in for what the pack wrote, by the entry's own `when`."""
    if "default" not in entry:
        return False
    when = entry.get("when", ABSENT)
    if not present:
        return True
    if when == ABSENT:
        return False
    if when == NONE:
        return value is None
    if when == BLANK:
        return value is None or value == ""
    if when == NOT_LIST:
        return not (isinstance(value, (list, tuple)) and value)
    if when == NOT_TEXT:
        return not (isinstance(value, str) and value.strip())
    return not value
