(() => {
  // desktop/src/lib/detect.js
  var TICKET = /[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+/;
  var WHOLE = new RegExp(`^${TICKET.source}$`);
  var hostOf = (url) => {
    try {
      return new URL(url).host.toLowerCase();
    } catch {
      return "";
    }
  };
  function readTicket(text) {
    const t = String(text || "").trim();
    if (!/^https?:\/\//i.test(t)) return { key: (WHOLE.exec(t.toUpperCase()) || [""])[0], host: "" };
    let path = "";
    try {
      const u = new URL(t);
      path = u.pathname + u.search;
    } catch {
      return { key: "", host: "" };
    }
    return { key: (TICKET.exec(path.toUpperCase()) || [""])[0], host: hostOf(t) };
  }
  function packsNaming({ key, host }, trackers) {
    const sited = host ? trackers.filter(([, t]) => hostOf(t.tracker) === host) : [];
    if (sited.length === 1) return [sited[0][0]];
    return (sited.length ? sited : trackers).filter(([, t]) => t.project && key.startsWith(`${String(t.project).toUpperCase()}-`)).map(([pack]) => pack);
  }

  // dashboard/src/page.js
  var SCREEN = "/api/plugins/cockpit/screen";
  var PUBLISH = "/api/plugins/cockpit/publish";
  var KICKOFF = "/api/plugins/cockpit/kickoff";
  var SETUP = "/api/plugins/cockpit/setup";
  var PANES = [
    ["inbox", "Inbox"],
    ["outbox", "Outbox"],
    ["board", "Board"],
    ["live", "Live"],
    ["tickets", "Tickets"],
    ["qa", "QA"],
    ["platform", "Platform"],
    ["usage", "Usage"],
    ["settings", "Settings"],
    ["chat", "Chat"]
  ];
  var MODES = ["intake", "test", "review", "analyst", "rework", "bumps"];
  var REPOS = "/api/plugins/cockpit/repos";
  var SETTINGS = "/api/plugins/cockpit/settings";
  var KICKOFF_MODES = "/api/plugins/cockpit/kickoff-modes";
  var SWITCHED = ["board", "platform", "usage", "settings", "chat"];
  var inPack = (url, pack) => pack ? `${url}?pack=${encodeURIComponent(pack)}` : url;
  var addressed = () => typeof window === "undefined" || !window.location ? "" : new URLSearchParams(window.location.search).get("pack") || "";
  function address(pack) {
    if (typeof window === "undefined" || !window.history || !window.location) return;
    const url = new URL(window.location.href);
    if (pack) url.searchParams.set("pack", pack);
    else url.searchParams.delete("pack");
    window.history.replaceState(window.history.state, "", url);
  }
  async function loadScreen(fetchJSON, pack) {
    return fetchJSON(inPack(SCREEN, pack));
  }
  function publishRequest(id, pack) {
    return {
      url: inPack(PUBLISH, pack),
      init: {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ id, confirm: id })
      }
    };
  }
  function kickoffRequest(ticket, mode, pack) {
    return {
      url: inPack(KICKOFF, pack),
      init: {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ticket, mode: mode || "intake" })
      }
    };
  }
  function formPack(ticket, picked, preferred, trackers) {
    if (picked) return picked;
    const read = readTicket(ticket);
    if (!read.key) return preferred;
    const named = packsNaming(read, trackers);
    return named.length === 1 ? named[0] : "";
  }
  function defaultPackRequest(name, pack) {
    return {
      url: inPack(SETTINGS, pack),
      init: {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ scope: "installation", default_pack: name })
      }
    };
  }
  function createPage(sdk2) {
    const { React } = sdk2;
    const { useState, useEffect } = sdk2.hooks;
    const fetchJSON = sdk2.fetchJSON;
    const { Card, CardHeader, CardTitle, CardContent, Button, Input, Select, SelectOption, Badge } = sdk2.components;
    function Page() {
      const [screen, setScreen] = useState(null);
      const [pane, setPane] = useState("inbox");
      const [error, setError] = useState("");
      const [notice, setNotice] = useState("");
      const [ticket, setTicket] = useState("");
      const [mode, setMode] = useState("intake");
      const [picked, setPicked] = useState(() => ({ inbox: addressed() }));
      const [own, setOwn] = useState({});
      const [chosen, setChosen] = useState("");
      const [trackers, setTrackers] = useState([]);
      const [about, setAbout] = useState(null);
      const [modes, setModes] = useState({ pack: "", names: MODES });
      const [dropped, setDropped] = useState("");
      const [wanted, setWanted] = useState("");
      useEffect(() => {
        let live = true;
        loadScreen(fetchJSON).then((data) => {
          if (live) setScreen(data);
        }).catch((err) => {
          if (live) setError(message(err));
        });
        return () => {
          live = false;
        };
      }, []);
      const unread = screen && screen.pack_errors || {};
      const packs = (screen && screen.packs || []).filter((name2) => !unread[name2]);
      const several = Boolean(screen && screen.packs && screen.packs.length > 1);
      const preferred = packs.includes(screen && screen.default_pack) ? screen.default_pack : packs[0] || "";
      const held = packs.includes(picked[pane]) ? picked[pane] : "";
      const pick = several ? held || (SWITCHED.includes(pane) ? preferred : "") : "";
      const target = several ? formPack(ticket, chosen, preferred, trackers) : "";
      useEffect(() => {
        if (!pick || own[pick]) return void 0;
        let live = true;
        loadScreen(fetchJSON, pick).then((data) => {
          if (live) setOwn((held2) => ({ ...held2, [pick]: data }));
        }).catch((err) => {
          if (live) setError(message(err));
        });
        return () => {
          live = false;
        };
      }, [pick, own]);
      useEffect(() => {
        if (!several || pane !== "tickets" || trackers.length) return;
        Promise.allSettled(packs.map((name2) => fetchJSON(inPack(REPOS, name2)))).then((answers) => {
          setTrackers(packs.map((name2, i) => [name2, answers[i].value]).filter(([, value]) => value));
        });
      }, [several, pane]);
      useEffect(() => {
        if (!several || pane !== "settings" || !pick || about && about.pack === pick) return;
        fetchJSON(inPack(SETTINGS, pick)).then((data) => setAbout({ ...data, pack: pick })).catch((err) => setError(message(err)));
      }, [several, pane, pick, about]);
      useEffect(() => {
        if (!several || pane !== "tickets" || !target || modes.pack === target) return;
        fetchJSON(inPack(KICKOFF_MODES, target)).then((data) => {
          const added = (data && data.modes || []).filter((entry) => entry.owner).map((entry) => entry.mode);
          const names = [...MODES, ...added.filter((name2) => !MODES.includes(name2))];
          setModes({ pack: target, names });
          if (!names.includes(mode)) {
            setDropped(`cleared for ${target}: mode ${mode}`);
            setMode("intake");
          }
        }).catch((err) => setError(message(err)));
      }, [several, pane, target, modes]);
      function onDefault() {
        const request = defaultPackRequest(wanted, pick);
        setError("");
        return fetchJSON(request.url, request.init).then(() => {
          setNotice(`default pack: ${wanted}`);
          setWanted("");
          setAbout(null);
          return refresh();
        }).catch((err) => {
          setError(message(err));
        });
      }
      function refresh() {
        return loadScreen(fetchJSON).then((data) => {
          setScreen(data);
          setOwn({});
          return data;
        });
      }
      function onPublish(id, pack) {
        const request = publishRequest(id, pack);
        setError("");
        return fetchJSON(request.url, request.init).then(() => {
          setNotice(pack ? `published ${id} (${pack})` : `published ${id}`);
          return refresh();
        }).catch((err) => {
          setError(message(err));
        });
      }
      function onKickoff() {
        if (several && !target) {
          setError(`choose the pack for ${ticket}`);
          return Promise.resolve();
        }
        const request = kickoffRequest(several ? readTicket(ticket).key || ticket : ticket, mode, target);
        setError("");
        return fetchJSON(request.url, request.init).then((row) => {
          setNotice((several ? `${target}: ` : "") + (row && row.title || "ok"));
          setChosen("");
          setDropped("");
          return refresh();
        }).catch((err) => {
          setError(message(err));
        });
      }
      function onSetup() {
        setError("");
        return fetchJSON(SETUP, { method: "POST" }).then(() => {
          setNotice("setup ok");
          return refresh();
        }).catch((err) => {
          setError(message(err));
        });
      }
      function choose(name2) {
        setPicked({ ...picked, [pane]: name2 });
        if (!SWITCHED.includes(pane)) address(name2);
      }
      function open(id) {
        setPane(id);
        setChosen("");
        setDropped("");
        if (!several) return;
        setPicked(Object.fromEntries(Object.entries(picked).filter(([name2]) => !SWITCHED.includes(name2))));
        address(SWITCHED.includes(id) ? "" : picked[id]);
      }
      const shown = pick ? own[pick] : screen;
      const actions = {
        onPublish,
        onKickoff,
        onSetup,
        ticket,
        setTicket,
        mode,
        setMode,
        several,
        pick,
        packs,
        target,
        setChosen,
        about: about && about.pack === pick ? about : null,
        wanted,
        setWanted,
        onDefault,
        modes: several ? modes.names : MODES,
        dropped
      };
      const name = screen ? screen.name : "Cockpit";
      const need = screen ? screen.need_you : 0;
      return React.createElement(
        "div",
        { className: "cockpit-page", "data-plugin-root": "cockpit" },
        React.createElement(
          "header",
          { className: "cockpit-head" },
          React.createElement("h2", null, name),
          React.createElement(Badge, several ? { title: split(screen.inbox) } : null, `cockpit \xB7 ${need} need you`),
          screen ? React.createElement("span", null, `gateway ${screen.gateway}`) : null
        ),
        React.createElement("nav", { className: "cockpit-nav" }, ...PANES.map(([id, label]) => React.createElement(Button, {
          key: id,
          onClick: () => open(id)
        }, label))),
        React.createElement(
          "div",
          { className: "cockpit-panel" },
          error ? React.createElement("p", { className: "cockpit-error" }, error) : null,
          notice ? React.createElement("p", null, notice) : null,
          ...several ? Object.entries(unread).map(([pack, reason]) => React.createElement("p", { key: pack, className: "cockpit-error" }, `project ${pack} cannot be read: ${reason}`)) : [],
          several ? packSelect(React, { Select, SelectOption }, "Pack", pick, SWITCHED.includes(pane) ? packs : ["", ...packs], choose) : null,
          shown ? drawPane(React, { Button, Input, Select, SelectOption }, shown, pane, actions) : error ? null : React.createElement("p", null, "Loading")
        )
      );
    }
    return Page;
  }
  function packSelect(React, ui, label, value, options, onPick) {
    return React.createElement(
      ui.Select,
      { value, "aria-label": label, onChange: (event) => onPick(event.target.value) },
      ...options.map((name) => React.createElement(ui.SelectOption, { key: name || "all", value: name }, name || (value === "" && label === "Pack for the kickoff" ? "choose the pack" : "All packs")))
    );
  }
  function split(items) {
    const by = {};
    for (const row of items || []) if (row.pack) by[row.pack] = (by[row.pack] || 0) + 1;
    return Object.entries(by).map(([pack, n]) => `${pack}: ${n}`).join(" \xB7 ");
  }
  var packOf = (row, actions) => actions.several ? row.pack || actions.pick : "";
  var labelled = (row, actions, line) => packOf(row, actions) ? `[${packOf(row, actions)}] ${line}` : line;
  function drawPane(React, ui, screen, pane, actions) {
    if (pane === "inbox") return inbox(React, ui, screen, actions);
    if (pane === "outbox") return rows(React, "Outbox", screen.outbox.map((row) => labelled(row, actions, intentLine(row))));
    if (pane === "board") return board(React, screen);
    if (pane === "live") return rows(React, "Live", screen.live.map((lane) => labelled(lane, actions, `${lane.lane} \xB7 ${lane.kind} \xB7 open ${lane.open}`)));
    if (pane === "tickets") return tickets(React, ui, screen, actions);
    if (pane === "qa") return rows(React, "QA evidence", screen.qa.map((entry) => typeof entry === "string" ? labelled({}, actions, entry) : labelled(entry, actions, entry.ticket)));
    if (pane === "platform") return platform(React, screen.platform);
    if (pane === "usage") return usage(React, screen);
    if (pane === "settings") return settings(React, ui, screen, actions);
    return chat(React, screen, actions);
  }
  function board(React, screen) {
    const columns = ["ready", "running", "review", "blocked"];
    const cards = screen.board_cards || [];
    return React.createElement(
      "section",
      { className: "cockpit-board" },
      React.createElement("h2", null, "Board"),
      cards.length ? React.createElement("div", { className: "cockpit-columns" }, ...columns.map((status) => {
        const rows2 = cards.filter((card) => columnOf(card.status) === status);
        return React.createElement(
          "div",
          { className: "cockpit-column", key: status },
          React.createElement("h3", null, status),
          ...rows2.map((card) => React.createElement(
            "article",
            { className: "cockpit-card", key: card.id },
            React.createElement("strong", null, card.title || card.id),
            React.createElement("p", null, card.lane || "unassigned")
          )),
          rows2.length ? null : React.createElement("p", { className: "cockpit-empty" }, "none")
        );
      })) : React.createElement("p", null, "none")
    );
  }
  function columnOf(status) {
    if (status === "in_progress" || status === "claimed" || status === "running") return "running";
    if (status === "review") return "review";
    if (status === "blocked") return "blocked";
    return "ready";
  }
  function inbox(React, ui, screen, actions) {
    const items = screen.inbox.map((row) => React.createElement(
      "li",
      { key: packOf(row, actions) + row.kind + row.id },
      labelled(row, actions, `${row.kind} \xB7 ${row.lane || "watcher"} \xB7 ${row.summary || row.id}`),
      row.kind === "publish" ? React.createElement(ui.Button, { onClick: () => actions.onPublish(row.id, packOf(row, actions)) }, "Publish") : null
    ));
    return React.createElement(
      "section",
      null,
      React.createElement("h2", null, "Inbox"),
      React.createElement("ul", null, ...items.length ? items : [React.createElement("li", { key: "empty" }, "Nothing needs you.")])
    );
  }
  function tickets(React, ui, screen, actions) {
    const lines = screen.tickets.map((row) => labelled(row, actions, `${row.ticket} \xB7 ${(row.cards || []).join(" ") || "no card"} \xB7 ${row.intents.length} intents \xB7 ${row.plan.join(", ") || "no plan"}`));
    return React.createElement(
      "section",
      null,
      React.createElement("h2", null, "Tickets"),
      list(React, lines),
      React.createElement(ui.Input, {
        value: actions.ticket,
        placeholder: "TASK-100",
        onChange: (event) => actions.setTicket(event.target.value)
      }),
      actions.several ? packSelect(React, ui, "Pack for the kickoff", actions.target, actions.target ? actions.packs : ["", ...actions.packs], actions.setChosen) : null,
      React.createElement(ui.Select, {
        value: actions.mode,
        onChange: (event) => actions.setMode(event.target.value)
      }, ...actions.modes.map((name) => React.createElement(ui.SelectOption, { key: name, value: name }, name))),
      actions.dropped ? React.createElement("p", null, actions.dropped) : null,
      React.createElement(ui.Button, { onClick: actions.onKickoff }, "Kickoff")
    );
  }
  function platform(React, data) {
    if (data.hidden) return React.createElement("section", null, React.createElement("h2", null, "Platform"), React.createElement("p", null, "No map.yaml in this workspace."));
    return React.createElement("section", null, React.createElement("h2", null, "Platform"), React.createElement("pre", null, data.text));
  }
  function usage(React, screen) {
    const budget = screen.usage.budget || {};
    return rows(React, "Usage", [
      `monthly cap ${budget.monthly_usd}`,
      `plan window ${budget.plan_window_max_pct}%`,
      `browser loan ${screen.usage.shared_chrome_hours}h`,
      ...Object.keys(screen.capacity || {}).map((key) => `${key}: ${screen.capacity[key]}`)
    ]);
  }
  function settings(React, ui, screen, actions) {
    const seats = screen.settings.seats || {};
    const lines = Object.keys(seats).map((key) => `${key}: ${seats[key]}`);
    const inst = actions.about && actions.about.installation;
    const caps = Object.entries(actions.about && actions.about.pack_settings && actions.about.pack_settings.seats_max || {});
    return React.createElement(
      "section",
      null,
      React.createElement("h2", null, "Settings"),
      inst && inst.warning ? React.createElement("p", { className: "cockpit-error" }, inst.warning) : null,
      inst ? React.createElement("h3", null, "Installation (all packs)") : null,
      inst ? packSelect(React, ui, "Default pack", actions.wanted || inst.default_pack, inst.packs, actions.setWanted) : null,
      inst ? React.createElement(ui.Button, { onClick: actions.onDefault, disabled: !actions.wanted || actions.wanted === inst.default_pack }, "Save default pack") : null,
      list(React, lines),
      inst ? React.createElement("h3", null, `Pack ${actions.pick}: the most of those seats it takes`) : null,
      inst ? list(React, caps.length ? caps.map(([key, most]) => `${key}: at most ${most}`) : ["no cap of its own"]) : null,
      React.createElement("p", null, "Provider and model stay in the pack."),
      React.createElement(ui.Button, { onClick: actions.onSetup }, "Set up")
    );
  }
  function chat(React, screen, actions) {
    const label = screen.chat.display_name || screen.display_name || "Chat";
    const sessions = screen.chat.sessions.length ? screen.chat.sessions : ["own"];
    return React.createElement(
      "section",
      null,
      React.createElement("h2", null, label),
      React.createElement("p", null, "One session per ticket. Live has Lanes and Coding."),
      list(React, sessions.map((session) => labelled({}, actions, session)))
    );
  }
  function rows(React, heading, lines) {
    return React.createElement("section", null, React.createElement("h2", null, heading), list(React, lines));
  }
  function list(React, lines) {
    const body = lines.length ? lines.map((line) => React.createElement("li", { key: line }, line)) : [React.createElement("li", { key: "empty" }, "none")];
    return React.createElement("ul", null, ...body);
  }
  function intentLine(row) {
    return `${row.status} \xB7 ${row.type} \xB7 ${row.ticket} \xB7 ${row.lane} \xB7 ${row.summary}`;
  }
  function message(err) {
    if (err && err.message) return err.message;
    return String(err);
  }

  // dashboard/src/entry.js
  var sdk = window.__HERMES_PLUGIN_SDK__;
  window.__HERMES_PLUGINS__.register("cockpit", createPage(sdk));
})();
