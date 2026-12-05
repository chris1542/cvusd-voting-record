/* Cajon Valley USD trustee voting-record site. Pure vanilla JS, no build. */
(function () {
  "use strict";
  var DATA = window.DATA || { meetings: [], trustees: [] };
  var INFO = window.TRUSTEE_INFO || {};
  var REL = window.RELATIONS || null;
  var app = document.getElementById("app");

  // ---- helpers ------------------------------------------------------------
  function el(html) { var t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]; }); }
  function initials(name) { return name.split(/[\s-]+/).map(function (p) { return p[0]; }).slice(0, 2).join("").toUpperCase(); }
  function fmtDate(iso) { var d = new Date(iso + "T00:00:00"); return isNaN(d) ? iso : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }
  function fmtClock(sec) { if (sec == null) return ""; var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60; var p = function (n) { return (n < 10 ? "0" : "") + n; }; return (h ? h + ":" + p(m) : m) + ":" + p(s); }
  function avatar(name, big) {
    var info = INFO[name] || {};
    var cls = "avatar";
    if (info.photo) return '<div class="' + cls + '"><img src="photos/' + esc(info.photo) + '" alt="' + esc(name) + '"></div>';
    return '<div class="' + cls + '">' + esc(initials(name)) + "</div>";
  }
  function allVotesFor(name) {
    var out = [];
    DATA.meetings.forEach(function (m) {
      m.votes.forEach(function (v, i) {
        var mine = v.votes[name];
        if (mine === "Aye" || mine === "Nay" || mine === "Abstain") out.push(Object.assign({ date: m.date, meetingVideo: m.video, minutesUrl: m.minutes_url, mine: mine, mid: m.id, vi: i }, v));
      });
    });
    return out;
  }
  function splitVotes() {
    var out = [];
    DATA.meetings.forEach(function (m) { m.votes.forEach(function (v, i) { if (v.split) out.push(Object.assign({ date: m.date, minutesUrl: m.minutes_url, mid: m.id, vi: i }, v)); }); });
    return out;
  }

  // ---- trustee remarks from the minutes (Phase 2; data from remarks.py) ----
  // remarks_index.js (small) says which votes have remarks; remarks.js (large)
  // is loaded only when a visitor opens remarks.
  var RIX = window.REMARKS_INDEX || null;
  var MEET_BY_ID = {};
  DATA.meetings.forEach(function (m) { MEET_BY_ID[m.id] = m; });
  function remarkCount(v) { return RIX && v.mid && RIX.votes[v.mid] ? (RIX.votes[v.mid][v.vi] || 0) : 0; }
  var remarkWaiters = null;
  function loadRemarks(cb) {
    if (window.REMARKS) return cb(true);
    if (remarkWaiters) { remarkWaiters.push(cb); return; }
    remarkWaiters = [cb];
    var s = document.createElement("script");
    s.src = "remarks.js";
    function done(ok) { var w = remarkWaiters; remarkWaiters = null; w.forEach(function (f) { f(ok && !!window.REMARKS); }); }
    s.onload = function () { done(true); };
    s.onerror = function () { done(false); };
    document.head.appendChild(s);
  }
  var REMARKS_NOTE = "Only trustees’ own words are shown. Lines by staff and members of the public are left out and marked. " +
    "Remarks on closed-session, student, personnel and public-comment items are not shown.";
  function remarkLabel(style) {
    var L = (window.REMARKS && window.REMARKS.labels) || {};
    return '<p class="rm-label">' + esc(L[style] || "") + "</p>";
  }
  function clipLink(video, t) {
    if (!video || t == null) return "";
    return ' <a class="rm-t" href="' + esc(video + (video.indexOf("?") > -1 ? "&" : "?") + "t=" + t) + '" target="_blank" rel="noopener">▶ ' + fmtClock(t) + "</a>";
  }
  function remarkLines(entries, video, only) {
    var out = [], skipped = 0;
    entries.forEach(function (e) {
      if (only && e.s && e.s !== only) { skipped++; return; }
      if (e.s) {
        if (skipped && only && out.length) out.push('<p class="rm-other">…</p>');
        skipped = 0;
        out.push('<p class="rm-line">' + esc(e.x) + clipLink(video, e.t) + "</p>");
      } else if (e.a) {
        out.push('<p class="rm-after">After the vote</p>');
      } else if (!only) {
        out.push('<p class="rm-other">… ' + e.o + (e.o === 1 ? " line" : " lines") + " by others; see the minutes</p>");
      } else skipped++;
    });
    return out.join("");
  }
  function openVoteRemarks(btn) {
    var box = btn.closest(".vote").querySelector(".rm-box");
    if (!box) return;
    if (!box.hidden) { box.hidden = true; btn.setAttribute("aria-expanded", "false"); return; }
    box.hidden = false; btn.setAttribute("aria-expanded", "true");
    if (box.getAttribute("data-filled")) return;
    box.innerHTML = '<p class="note">Loading remarks…</p>';
    loadRemarks(function (ok) {
      var r = ok && window.REMARKS.meetings[btn.getAttribute("data-mid")];
      var es = r && r.votes[btn.getAttribute("data-vi")];
      if (!es) { box.innerHTML = '<p class="note">Remarks could not be loaded.</p>'; return; }
      box.innerHTML = '<div class="rm-head">Trustee remarks on this item</div>' + remarkLabel(r.style) +
        remarkLines(es, btn.getAttribute("data-video")) + '<p class="note">' + esc(REMARKS_NOTE) + "</p>";
      box.setAttribute("data-filled", "1");
    });
  }
  app.addEventListener("click", function (e) {
    var b = e.target.closest(".rm-toggle");
    if (b) openVoteRemarks(b);
  });

  // remarks outside votes (Board Reports, Future Agenda Items, discussion items)
  function trusteeRemarkGroups(name) {
    var out = [];
    Object.keys(window.REMARKS.meetings).forEach(function (mid) {
      var r = window.REMARKS.meetings[mid], m = MEET_BY_ID[mid];
      if (!m) return;
      r.other.forEach(function (g) {
        if (g.entries.some(function (e) { return e.s === name; })) out.push({ m: m, g: g, style: r.style });
      });
    });
    out.sort(function (a, b) { return a.m.date < b.m.date ? 1 : a.m.date > b.m.date ? -1 : 0; });
    return out;
  }
  function remarkGroupHtml(x, name) {
    var g = x.g, label = g.heading || g.section || "Remarks";
    if (g.after) label += " (after the vote on " + g.after.replace(/^[A-Z0-9]+\.\s*/, "") + ")";
    return '<div class="rm-group">' +
      '<div class="rm-ghead"><b>' + esc(label) + '</b><span class="muted"> · ' + fmtDate(x.m.date) + "</span>" +
        (x.m.minutes_url ? ' <a class="rm-min" href="' + esc(x.m.minutes_url) + '" target="_blank" rel="noopener">📄 Minutes</a>' : "") + "</div>" +
      remarkLabel(x.style) + remarkLines(g.entries, x.m.video, name) + "</div>";
  }
  function trusteeRemarksSection(name) {
    if (!RIX || RIX.trustees.indexOf(name) < 0) return "";
    return '<details class="splitbox" id="rmbox">' +
      '<summary><span class="chev">▸</span> Other remarks in the minutes</summary>' +
      '<div class="splitbody"><div class="callout">What ' + esc(name) + " said in parts of meetings with no vote: Board Reports, Future Agenda Items, " +
        "information and discussion items, and items with no vote recorded on this site. Remarks on an item that was voted on appear under that vote below. " + esc(REMARKS_NOTE) + "</div>" +
        '<div id="rmlist"><p class="note">Loading…</p></div></div></details>';
  }
  function wireTrusteeRemarks(name) {
    var box = document.getElementById("rmbox");
    if (!box) return;
    var shown = 0, groups = null, PAGE = 25;
    function more() {
      var list = document.getElementById("rmlist");
      var next = groups.slice(shown, shown + PAGE);
      shown += next.length;
      var html = next.map(function (x) { return remarkGroupHtml(x, name); }).join("");
      var btn = list.querySelector(".rm-more"); if (btn) btn.remove();
      list.insertAdjacentHTML("beforeend", html +
        (shown < groups.length ? '<button class="chip rm-more">Show more (' + (groups.length - shown) + " left)</button>" : ""));
      var nb = list.querySelector(".rm-more"); if (nb) nb.addEventListener("click", more);
    }
    box.addEventListener("toggle", function () {
      if (!box.open || groups) return;
      loadRemarks(function (ok) {
        var list = document.getElementById("rmlist");
        if (!ok) { list.innerHTML = '<p class="note">Remarks could not be loaded.</p>'; return; }
        groups = trusteeRemarkGroups(name);
        list.innerHTML = groups.length ? "" : '<p class="note">No remarks outside votes.</p>';
        if (groups.length) more();
      });
    });
  }

  // ---- voting relationships (Phase 1; figures from analyze.py) ------------
  var BASIS_LABEL = { contested: "Contested votes", all: "All votes" };
  function pairKey(a, b) { return a < b ? a + "|" + b : b + "|" + a; }
  function pairStat(store, a, b) { return store ? store[pairKey(a, b)] : null; }
  function first(name) { return name.split(" ")[0]; }
  // Whole percent, except never show 100% (or 0%) unless it is exactly that.
  function pctText(agree, n) {
    if (!n) return "—";
    if (agree === n) return "100%";
    if (agree === 0) return "0%";
    var p = 100 * agree / n;
    if (p >= 99.5) return (Math.floor(p * 10) / 10).toFixed(1) + "%";
    if (p < 0.5) return (Math.ceil(p * 10) / 10).toFixed(1) + "%";
    return Math.round(p) + "%";
  }
  function pairHref(a, b) { return "#/pair/" + encodeURIComponent(a) + "/" + encodeURIComponent(b); }
  function heatColor(p) {
    if (p == null) return "";
    var mix = Math.round(8 + p * 0.8);  // 0% -> 8%, 100% -> 88% accent
    return "background:color-mix(in srgb, var(--accent) " + mix + "%, var(--surface));" + (mix > 55 ? "color:#fff;" : "");
  }
  function heatmap(names, basis) {
    var store = REL.pairs[basis];
    var head = "<tr><th></th>" + names.map(function (n) { return '<th scope="col" title="' + esc(n) + '">' + esc(first(n)) + "</th>"; }).join("") + "</tr>";
    var rows = names.map(function (a) {
      return '<tr><th scope="row" title="' + esc(a) + '">' + esc(first(a)) + "</th>" + names.map(function (b) {
        if (a === b) return '<td class="hm-self"></td>';
        var s = pairStat(store, a, b);
        if (!s || !s.n) return '<td class="hm-none">—</td>';
        return '<td style="' + heatColor(s.pct) + '"><a class="hm-link" href="' + pairHref(a, b) + '" title="' + esc(a) + " and " + esc(b) + ": voted the same way on " + s.agree + " of " + s.n + " " + BASIS_LABEL[basis].toLowerCase() + ' (click to see the votes)"><b>' + pctText(s.agree, s.n) + "</b><small>of " + s.n + "</small></a></td>";
      }).join("") + "</tr>";
    }).join("");
    return '<div class="hm-box"><h3>' + BASIS_LABEL[basis] + ' <span class="muted">· ' + (basis === "contested" ? REL.totals.contested : REL.totals.votes) + " votes</span></h3>" +
      '<div class="hm-scroll"><table class="heatmap">' + head + rows + "</table></div></div>";
  }
  function relationsHome(current) {
    if (!REL || current.length < 2) return "";
    return '<div class="section-title">How often trustees vote the same way</div>' +
      '<div class="hm-grid">' + heatmap(current, "contested") + heatmap(current, "all") + "</div>" +
      '<div class="callout">Each square shows how often two trustees voted the same way, out of the votes both of them cast as Aye or Nay (abstentions and absences are left out). ' +
      "<b>Contested votes</b> are the " + REL.totals.contested + " votes with at least one Aye and at least one Nay. " +
      "<b>All votes</b> includes unanimous ones; because about 9 in 10 votes are unanimous, every pair agrees most of the time there. " +
      "Counts cover the time both trustees served together. Each trustee's page breaks this down by board year.</div>";
  }
  function relationsTrustee(name) {
    if (!REL) return "";
    var others = REL.trustees.filter(function (n) {
      var s = pairStat(REL.pairs.all, name, n);
      return n !== name && s && s.n >= 20;
    });
    if (!others.length) return "";
    others.sort(function (a, b) {
      var sa = pairStat(REL.pairs.contested, name, a), sb = pairStat(REL.pairs.contested, name, b);
      var pa = sa && sa.n ? sa.pct : -1, pb = sb && sb.n ? sb.pct : -1;
      return pb - pa;
    });
    function cell(s) {
      if (!s || !s.n) return '<td class="muted">—</td>';
      var few = s.n < 10 ? ' class="few" title="Fewer than 10 votes"' : "";
      return "<td" + few + '><div class="bar"><span style="width:' + s.pct + '%"></span></div><b>' + pctText(s.agree, s.n) + "</b> <small class=\"muted\">" + s.agree + " of " + s.n + "</small></td>";
    }
    var rows = others.map(function (n) {
      var cur = REL.current.indexOf(n) > -1;
      return '<tr><th scope="row"><a href="#/trustee/' + encodeURIComponent(n) + '">' + esc(n) + "</a>" + (cur ? "" : ' <small class="muted">former</small>') + "</th>" +
        cell(pairStat(REL.pairs.contested, name, n)) + cell(pairStat(REL.pairs.all, name, n)) +
        '<td><a href="' + pairHref(name, n) + '">See votes</a></td></tr>';
    }).join("");
    var mc = REL.majority.contested[name], ma = REL.majority.all[name];
    function majTile(m, label) {
      return '<div class="tile"><b>' + (m && m.n ? pctText(m["with"], m.n) : "—") + "</b><span>With the majority, " + label + (m && m.n ? " (" + m["with"] + " of " + m.n + ")" : "") + "</span></div>";
    }
    return '<div class="section-title">Votes the same way as…</div>' +
      '<div class="summary">' + majTile(mc, "contested votes") + majTile(ma, "all votes") + "</div>" +
      '<div class="panel"><div class="tbl-scroll"><table class="agree">' +
        "<tr><th></th><th>Contested votes</th><th>All votes</th><th></th></tr>" + rows +
      "</table></div>" +
      '<p class="note">Share of votes where both cast Aye or Nay and voted the same way. Contested votes have at least one Aye and one Nay. Faded figures rest on fewer than 10 votes. “With the majority” leaves out tied votes.</p></div>' +
      '<div class="section-title">By board year</div>' +
      '<div class="filters" id="yrbasis">' +
        '<button class="chip active" data-b="contested">Contested votes</button>' +
        '<button class="chip" data-b="all">All votes</button>' +
      "</div>" +
      '<div class="panel" id="yrtable">' + yearTable(name, others, "contested") + "</div>";
  }
  function yearTable(name, others, basis) {
    var years = REL.years.filter(function (y) { return y.members.indexOf(name) > -1; });
    if (!years.length) return '<div class="empty">No board years.</div>';
    function cell(s) {
      if (!s || !s.n) return '<td class="muted">—</td>';
      var faint = s.n < 10 ? ' class="few" title="Fewer than 10 votes"' : "";
      return "<td" + faint + ' style="' + heatColor(s.pct) + '"><b>' + pctText(s.agree, s.n) + "</b><small>of " + s.n + "</small></td>";
    }
    var head = '<tr><th></th>' + years.map(function (y) { return '<th scope="col">' + esc(y.label.replace(/Dec (\d{4}) – Dec (\d{4})/, "$1–$2")) + "</th>"; }).join("") + "</tr>";
    var maj = '<tr><th scope="row">With the majority</th>' + years.map(function (y) {
      var m = y.majority[basis][name]; return cell(m ? { agree: m["with"], pct: m.pct, n: m.n } : null);
    }).join("") + "</tr>";
    var rows = others.map(function (n) {
      if (!years.some(function (y) { return pairStat(y.pairs[basis], name, n); })) return "";
      return '<tr><th scope="row">' + esc(n) + "</th>" + years.map(function (y) { return cell(pairStat(y.pairs[basis], name, n)); }).join("") + "</tr>";
    }).join("");
    return '<div class="tbl-scroll"><table class="heatmap years">' + head + maj + rows + "</table></div>" +
      '<p class="note">Board years run from Dec 8 to the next Dec 7, so each starts with the December reorganization meeting, when newly elected trustees are seated. Faded cells have fewer than 10 votes; — means no votes to compare.</p>';
  }

  // ---- home ---------------------------------------------------------------
  function renderHome() {
    var withVotes = DATA.meetings.filter(function (m) { return m.votes.length; });
    var meetingCount = withVotes.length;
    var voteCount = withVotes.reduce(function (a, m) { return a + m.votes.length; }, 0);
    var dateRange = "";
    if (meetingCount) {
      var ds = withVotes.map(function (m) { return m.date; }).sort();
      dateRange = fmtDate(ds[0]) + (ds.length > 1 ? " – " + fmtDate(ds[ds.length - 1]) : "");
    }
    function card(t) {
      var info = INFO[t.name] || {};
      var y0 = (t.first || "").slice(0, 4), y1 = (t.last || "").slice(0, 4);
      var tenure = t.current ? "Since " + y0 : y0 + "–" + y1;
      return (
        '<a class="card" href="#/trustee/' + encodeURIComponent(t.name) + '">' +
          '<div class="card-top">' + avatar(t.name) +
            "<div>" +
              "<h3>" + esc(t.name) + "</h3>" +
              '<div class="seat">' + esc(info.seat || tenure) + "</div>" +
              (info.upForElection ? '<span class="badge-ballot">On the ballot</span>' : "") +
            "</div>" +
          "</div>" +
          '<div class="card-stats">' +
            '<div class="stat"><b>' + t.totals.total + "</b><span>Votes</span></div>" +
            '<div class="stat abstain"><b>' + t.totals.abstain + "</b><span>Abstain</span></div>" +
            '<div class="stat nay"><b>' + t.totals.nay + "</b><span>Nay</span></div>" +
            '<div class="stat"><b>' + t.motions + "</b><span>Motions</span></div>" +
          "</div>" +
        "</a>"
      );
    }
    var current = DATA.trustees.filter(function (t) { return t.current; });
    var former = DATA.trustees.filter(function (t) { return !t.current; });

    var splits = splitVotes();
    var withNay = splits.filter(function (v) { return Object.keys(v.votes).some(function (n) { return v.votes[n] === "Nay"; }); }).length;
    var splitSection = splits.length
      ? '<details class="splitbox" id="splitbox">' +
          "<summary><span class=\"chev\">▸</span> Split votes — where trustees didn't agree <span class=\"count\">" + splits.length + "</span></summary>" +
          '<div class="splitbody">' +
            '<div class="callout">Of ' + voteCount + " recorded votes, <b>" + splits.length + "</b> were not unanimous — <b>" + withNay + "</b> with at least one “No” vote and the rest with an abstention. These are the moments that most distinguish one trustee from another. Most recent first.</div>" +
            '<div class="votes" id="splitlist"></div>' +
          "</div>" +
        "</details>"
      : "";

    app.innerHTML =
      '<section class="hero">' +
        "<h1>How your school board voted</h1>" +
        "<p>Pick a trustee to see every recorded vote they've made on the Cajon Valley Union School District Board — back to 2014. Each vote links to the exact moment in the official meeting video and to the official minutes.</p>" +
      "</section>" +
      '<div class="callout">Showing <b>' + voteCount + "</b> recorded votes across <b>" + meetingCount + "</b> meeting" + (meetingCount === 1 ? "" : "s") + (dateRange ? " (" + dateRange + ")" : "") + ". <b>Motions</b> counts how often a trustee <em>initiated</em> an action — a signal of who drives the agenda.</div>" +
      '<div class="section-title">Current board</div>' +
      '<div class="grid">' + current.map(card).join("") + "</div>" +
      relationsHome(current.map(function (t) { return t.name; })) +
      splitSection +
      (former.length ? '<div class="section-title">Former trustees</div><div class="grid">' + former.map(card).join("") + "</div>" : "");
    var box = document.getElementById("splitbox");
    if (box) box.addEventListener("toggle", function () {
      var list = document.getElementById("splitlist");
      if (box.open && list && !list.childNodes.length)
        list.innerHTML = splits.map(function (v) { return voteRow(v, null); }).join("");
    });
    setFooter();
  }

  // ---- vote row -----------------------------------------------------------
  function voteRow(v, mine, pillHtml) {
    var pill = pillHtml ? pillHtml : mine ? '<div class="vpill ' + mine + '">' + mine + "</div>" : '<div class="vpill" style="background:var(--surface-2);color:var(--muted)">Vote</div>';
    var link = v.video ? v.video + (v.video.indexOf("?") > -1 ? "&" : "?") + "t=" + v.t : null;
    var tags = [];
    if (v.split) tags.push('<span class="tag split">Split vote</span>');
    if (v.section) tags.push('<span class="tag">' + esc(v.section.replace(/^\d+\.\s*/, "")) + "</span>");
    if (v.inferred) tags.push('<span class="tag">unanimous (roll not listed)</span>');
    var rollcall = Object.keys(v.votes).map(function (n) {
      var val = v.votes[n];
      var color = val === "Aye" ? "var(--aye)" : val === "Nay" ? "var(--nay)" : val === "Abstain" ? "var(--abstain)" : "var(--muted)";
      return '<span class="rc"><b>' + esc(n.split(" ")[0]) + '</b>: <span style="color:' + color + '">' + esc(val) + "</span></span>";
    }).join("");
    var nrm = remarkCount(v);
    var desc = v.desc ? (v.desc.length > 180 ? v.desc.slice(0, 177) + "…" : v.desc) : "";
    var actions =
      '<div class="vactions">' +
        (link ? '<a class="watch" href="' + esc(link) + '" target="_blank" rel="noopener">▶ Watch ' + fmtClock(v.t) + "</a>" : "") +
        (v.minutesUrl ? '<a class="watch minutes" href="' + esc(v.minutesUrl) + '" target="_blank" rel="noopener">📄 Minutes</a>' : "") +
        (nrm ? '<button class="watch rm-toggle" aria-expanded="false" data-mid="' + esc(v.mid) + '" data-vi="' + v.vi + '" data-video="' + esc(v.video || "") + '">💬 Remarks (' + nrm + ")</button>" : "") +
      "</div>";
    return (
      '<div class="vote">' +
        pill +
        '<div class="vmain">' +
          "<h4>" + esc(v.item) + "</h4>" +
          '<div class="sub">' + fmtDate(v.date) + " · " + esc(v.result || "") +
            (v.motion_by ? " · moved by " + esc(v.motion_by.split(" ")[0]) : "") +
            (v.second_by ? ", 2nd " + esc(v.second_by.split(" ")[0]) : "") + "</div>" +
          (desc ? '<div class="vdesc">' + esc(desc) + "</div>" : "") +
          '<div class="tags">' + tags.join("") + "</div>" +
          '<div class="rollcall">' + rollcall + "</div>" +
        "</div>" +
        actions +
        (nrm ? '<div class="rm-box" hidden></div>' : "") +
      "</div>"
    );
  }

  // ---- pair: the votes behind one agreement figure --------------------------
  var pairFilter = "contested";
  function renderPair(a, b) {
    var known = REL && REL.trustees.indexOf(a) > -1 && REL.trustees.indexOf(b) > -1 && a !== b;
    if (!known) { app.innerHTML = '<p class="back"><a href="#/">← Back</a></p><div class="empty">Unknown pair of trustees.</div>'; return; }
    var rows = [];
    DATA.meetings.forEach(function (m) {
      m.votes.forEach(function (v, i) {
        var va = v.votes[a], vb = v.votes[b];
        if ((va !== "Aye" && va !== "Nay") || (vb !== "Aye" && vb !== "Nay")) return;
        var cast = Object.keys(v.votes).filter(function (n) { return REL.trustees.indexOf(n) > -1; }).map(function (n) { return v.votes[n]; });
        var contested = cast.indexOf("Aye") > -1 && cast.indexOf("Nay") > -1;
        rows.push(Object.assign({ date: m.date, minutesUrl: m.minutes_url, mid: m.id, vi: i, same: va === vb, contested: contested, va: va, vb: vb }, v));
      });
    });
    var sc = pairStat(REL.pairs.contested, a, b), sa = pairStat(REL.pairs.all, a, b);
    function list() {
      var f = rows.filter(function (r) {
        if (pairFilter === "contested") return r.contested;
        if (pairFilter === "differ") return !r.same;
        return true;
      });
      if (!f.length) return '<div class="empty">No votes match this filter.</div>';
      var shown = f.slice(0, 400);
      return '<div class="votes">' + shown.map(function (r) {
        var pill = '<div class="vpill ' + (r.same ? "Aye" : "Nay") + '" title="' + esc(first(a)) + ": " + r.va + ", " + esc(first(b)) + ": " + r.vb + '">' + (r.same ? "Same" : "Differed") + "</div>";
        return voteRow(r, null, pill);
      }).join("") + "</div>" + (f.length > shown.length ? '<p class="note">Showing the most recent ' + shown.length + " of " + f.length + ".</p>" : "");
    }
    var differ = rows.filter(function (r) { return !r.same; }).length;
    var contestedN = rows.filter(function (r) { return r.contested; }).length;
    app.innerHTML =
      '<p class="back"><a href="#/">← All trustees</a></p>' +
      '<h1 class="pair-title"><a href="#/trustee/' + encodeURIComponent(a) + '">' + esc(a) + '</a> <span class="muted">and</span> <a href="#/trustee/' + encodeURIComponent(b) + '">' + esc(b) + "</a></h1>" +
      '<div class="summary">' +
        '<div class="tile"><b>' + (sc ? pctText(sc.agree, sc.n) : "—") + "</b><span>Voted the same way, contested votes" + (sc ? " (" + sc.agree + " of " + sc.n + ")" : "") + "</span></div>" +
        '<div class="tile"><b>' + (sa ? pctText(sa.agree, sa.n) : "—") + "</b><span>Voted the same way, all votes" + (sa ? " (" + sa.agree + " of " + sa.n + ")" : "") + "</span></div>" +
      "</div>" +
      '<div class="callout">Every vote where both ' + esc(first(a)) + " and " + esc(first(b)) + " voted Aye or Nay. Each row shows the full roll call and links to the video and minutes, so each figure above can be checked. Most recent first.</div>" +
      '<div class="filters" id="pfilters">' +
        '<button class="chip' + (pairFilter === "contested" ? " active" : "") + '" data-f="contested">Contested ' + contestedN + "</button>" +
        '<button class="chip' + (pairFilter === "differ" ? " active" : "") + '" data-f="differ">Voted differently ' + differ + "</button>" +
        '<button class="chip' + (pairFilter === "all" ? " active" : "") + '" data-f="all">All ' + rows.length + "</button>" +
      "</div>" +
      '<div id="pairlist">' + list() + "</div>";
    document.getElementById("pfilters").addEventListener("click", function (e) {
      var c = e.target.closest(".chip"); if (!c) return;
      pairFilter = c.getAttribute("data-f");
      Array.prototype.forEach.call(this.children, function (ch) { ch.classList.toggle("active", ch === c); });
      document.getElementById("pairlist").innerHTML = list();
    });
    setFooter();
  }

  // ---- trustee ------------------------------------------------------------
  var currentFilter = "all";
  function renderTrustee(name) {
    var t = DATA.trustees.filter(function (x) { return x.name === name; })[0];
    if (!t) { app.innerHTML = '<p class="back"><a href="#/">← Back</a></p><div class="empty">Unknown trustee.</div>'; return; }
    var info = INFO[name] || {};
    var votes = allVotesFor(name);
    var nDiscussed = votes.filter(function (v) { return remarkCount(v) > 0; }).length;

    function list() {
      var filtered = votes.filter(function (v) {
        if (currentFilter === "all") return true;
        if (currentFilter === "split") return v.split;
        if (currentFilter === "remarks") return remarkCount(v) > 0;
        return v.mine === currentFilter;
      });
      return filtered.length
        ? '<div class="votes">' + filtered.map(function (v) { return voteRow(v, v.mine); }).join("") + "</div>"
        : '<div class="empty">No votes match this filter.</div>';
    }

    var metaBits = [];
    var y0 = (t.first || "").slice(0, 4), y1 = (t.last || "").slice(0, 4);
    metaBits.push(t.current ? "On the board since " + y0 : "Served " + y0 + "–" + y1);
    if (info.seat) metaBits.push(esc(info.seat));
    if (info.termEnds) metaBits.push("Term ends " + esc(info.termEnds));
    if (t.current && info.upForElection) metaBits.push('<span class="badge-ballot">On the ballot</span>');
    else if (!t.current) metaBits.push('<span class="badge-ballot" style="color:var(--muted);background:var(--surface-2)">Former trustee</span>');

    app.innerHTML =
      '<p class="back"><a href="#/">← All trustees</a></p>' +
      '<div class="profile">' + avatar(name, true) +
        "<div><h1>" + esc(name) + "</h1>" +
          (metaBits.length ? '<div class="meta">' + metaBits.join(" · ") + "</div>" : "") +
          (info.bio ? '<div class="meta">' + esc(info.bio) + "</div>" : "") +
        "</div>" +
      "</div>" +
      '<div class="summary">' +
        '<div class="tile"><b>' + t.totals.total + "</b><span>Recorded votes</span></div>" +
        '<div class="tile"><b style="color:var(--aye)">' + t.totals.aye + "</b><span>Aye</span></div>" +
        '<div class="tile"><b style="color:var(--nay)">' + t.totals.nay + "</b><span>Nay</span></div>" +
        '<div class="tile"><b style="color:var(--abstain)">' + t.totals.abstain + "</b><span>Abstain</span></div>" +
        '<div class="tile"><b>' + t.motions + "</b><span>Motions made</span></div>" +
        '<div class="tile"><b>' + t.seconds + "</b><span>Seconds</span></div>" +
      "</div>" +
      relationsTrustee(name) +
      trusteeRemarksSection(name) +
      '<div class="section-title">Every recorded vote</div>' +
      '<div class="filters" id="filters">' +
        chip("all", "All " + votes.length) +
        chip("Aye", "Aye " + t.totals.aye) +
        chip("Nay", "Nay " + t.totals.nay) +
        chip("Abstain", "Abstain " + t.totals.abstain) +
        chip("split", "Split votes") +
        (nDiscussed ? chip("remarks", "With remarks " + nDiscussed) : "") +
      "</div>" +
      '<div id="votelist">' + list() + "</div>";

    document.getElementById("filters").addEventListener("click", function (e) {
      var c = e.target.closest(".chip"); if (!c) return;
      currentFilter = c.getAttribute("data-f");
      Array.prototype.forEach.call(this.children, function (ch) { ch.classList.toggle("active", ch.getAttribute("data-f") === currentFilter); });
      document.getElementById("votelist").innerHTML = list();
    });
    wireTrusteeRemarks(name);
    var yb = document.getElementById("yrbasis");
    if (yb) yb.addEventListener("click", function (e) {
      var c = e.target.closest(".chip"); if (!c) return;
      var basis = c.getAttribute("data-b");
      Array.prototype.forEach.call(this.children, function (ch) { ch.classList.toggle("active", ch === c); });
      var others = Array.prototype.map.call(document.querySelectorAll("table.agree th[scope=row] a"), function (a) { return a.textContent; });
      document.getElementById("yrtable").innerHTML = yearTable(name, others, basis);
    });
    setFooter();
  }
  function chip(f, label) { return '<button class="chip' + (currentFilter === f ? " active" : "") + '" data-f="' + f + '">' + esc(label) + "</button>"; }

  // ---- footer + router ----------------------------------------------------
  function setFooter() {
    var f = document.getElementById("footer-meta");
    if (f && DATA.generated) f.textContent = "Data generated " + fmtDate(DATA.generated) + " · " + DATA.meetings.length + " meetings parsed.";
  }
  function route() {
    var h = location.hash.replace(/^#\/?/, "");
    currentFilter = "all";
    window.scrollTo(0, 0);
    pairFilter = "contested";
    if (h.indexOf("trustee/") === 0) renderTrustee(decodeURIComponent(h.slice("trustee/".length)));
    else if (h.indexOf("pair/") === 0) {
      var parts = h.slice("pair/".length).split("/");
      renderPair(decodeURIComponent(parts[0] || ""), decodeURIComponent(parts[1] || ""));
    }
    else renderHome();
  }
  window.addEventListener("hashchange", route);

  // ---- theme --------------------------------------------------------------
  var toggle = document.getElementById("theme-toggle");
  var saved = null; try { saved = localStorage.getItem("cvusd-theme"); } catch (e) {}
  if (saved) document.documentElement.setAttribute("data-theme", saved);
  toggle.addEventListener("click", function () {
    var cur = document.documentElement.getAttribute("data-theme");
    var isDark = cur ? cur === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    var next = isDark ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("cvusd-theme", next); } catch (e) {}
  });

  route();
})();
