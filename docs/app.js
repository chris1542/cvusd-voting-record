/* Cajon Valley USD trustee voting-record site. Pure vanilla JS, no build. */
(function () {
  "use strict";
  var DATA = window.DATA || { meetings: [], trustees: [] };
  var INFO = window.TRUSTEE_INFO || {};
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
      m.votes.forEach(function (v) {
        var mine = v.votes[name];
        if (mine === "Aye" || mine === "Nay" || mine === "Abstain") out.push(Object.assign({ date: m.date, meetingVideo: m.video, minutesUrl: m.minutes_url, mine: mine }, v));
      });
    });
    return out;
  }
  function splitVotes() {
    var out = [];
    DATA.meetings.forEach(function (m) { m.votes.forEach(function (v) { if (v.split) out.push(Object.assign({ date: m.date, minutesUrl: m.minutes_url }, v)); }); });
    return out;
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
  function voteRow(v, mine) {
    var pill = mine ? '<div class="vpill ' + mine + '">' + mine + "</div>" : '<div class="vpill" style="background:var(--surface-2);color:var(--muted)">Vote</div>';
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
    var desc = v.desc ? (v.desc.length > 180 ? v.desc.slice(0, 177) + "…" : v.desc) : "";
    var actions =
      '<div class="vactions">' +
        (link ? '<a class="watch" href="' + esc(link) + '" target="_blank" rel="noopener">▶ Watch ' + fmtClock(v.t) + "</a>" : "") +
        (v.minutesUrl ? '<a class="watch minutes" href="' + esc(v.minutesUrl) + '" target="_blank" rel="noopener">📄 Minutes</a>' : "") +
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
      "</div>"
    );
  }

  // ---- trustee ------------------------------------------------------------
  var currentFilter = "all";
  function renderTrustee(name) {
    var t = DATA.trustees.filter(function (x) { return x.name === name; })[0];
    if (!t) { app.innerHTML = '<p class="back"><a href="#/">← Back</a></p><div class="empty">Unknown trustee.</div>'; return; }
    var info = INFO[name] || {};
    var votes = allVotesFor(name);

    function list() {
      var filtered = votes.filter(function (v) {
        if (currentFilter === "all") return true;
        if (currentFilter === "split") return v.split;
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
      '<div class="filters" id="filters">' +
        chip("all", "All " + votes.length) +
        chip("Aye", "Aye " + t.totals.aye) +
        chip("Nay", "Nay " + t.totals.nay) +
        chip("Abstain", "Abstain " + t.totals.abstain) +
        chip("split", "Split votes") +
      "</div>" +
      '<div id="votelist">' + list() + "</div>";

    document.getElementById("filters").addEventListener("click", function (e) {
      var c = e.target.closest(".chip"); if (!c) return;
      currentFilter = c.getAttribute("data-f");
      Array.prototype.forEach.call(this.children, function (ch) { ch.classList.toggle("active", ch.getAttribute("data-f") === currentFilter); });
      document.getElementById("votelist").innerHTML = list();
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
    if (h.indexOf("trustee/") === 0) renderTrustee(decodeURIComponent(h.slice("trustee/".length)));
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
