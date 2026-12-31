# PURPOSE: Google-CLI minimal web terminal (index.html, mind state §1.3).
"""Google-CLI minimal web terminal (index.html, mind state §1.3).

Single page, no build step, no external asset, no CDN. Prompt is
`vinny@gcloud-sovereign:~$`; every result prints under `[pickle-rick-c137]`.
Renders on a phone: 16px input (no iOS zoom), safe-area padding, wrapping output.
"""

from __future__ import annotations

TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0b0e0c">
<title>honeycomb · __PROMPT__</title>
<style>
  :root{
    --bg:#0b0e0c; --panel:#0f1411; --fg:#c9d4c9; --dim:#6f8070; --line:#1c2620;
    --green:#7ee787; --amber:#e3b341; --red:#ff7b72; --cyan:#79c0ff; --violet:#bc8cff;
  }
  *{box-sizing:border-box}
  html,body{height:100%;margin:0}
  body{
    background:var(--bg); color:var(--fg);
    font:13px/1.55 ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
    display:flex; flex-direction:column; min-height:100dvh;
    -webkit-text-size-adjust:100%;
  }
  header{
    display:flex; align-items:center; justify-content:space-between; gap:8px;
    padding:10px 14px; border-bottom:1px solid var(--line);
    background:linear-gradient(180deg,#0e1310,#0b0e0c); position:sticky; top:0; z-index:5;
  }
  .brand{display:flex; align-items:center; gap:8px; font-size:12px; letter-spacing:.02em}
  .dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green)}
  .brand b{font-weight:600;color:#e6efe6}
  .ver{color:var(--dim);font-size:11px}
  .live{color:var(--dim);font-size:11px;white-space:nowrap}
  main{flex:1; display:flex; flex-direction:column; min-height:0}
  #out{
    flex:1; overflow-y:auto; padding:14px 14px 6px;
    white-space:pre-wrap; word-break:break-word;
    scrollbar-width:thin; scrollbar-color:#26332a transparent;
  }
  .blk{margin:0 0 10px}
  .ps{color:var(--dim)}
  .ps .u{color:var(--green)}
  .sigil{color:var(--violet)}
  .sigil.bad{color:var(--red)}
  .ok{color:var(--fg)}
  .err{color:var(--red)}
  .muted{color:var(--dim)}
  .meta{color:var(--cyan);font-size:11px}
  .json{
    margin:6px 0 0; padding:8px 10px; border-left:2px solid #24312a;
    background:#0d120f; color:#9fb0a2; font-size:11.5px; overflow-x:auto;
  }
  details summary{cursor:pointer;color:var(--dim);font-size:11px;list-style:none}
  details summary::-webkit-details-marker{display:none}
  details summary::before{content:"▸ "; color:var(--dim)}
  details[open] summary::before{content:"▾ "}
  form{
    display:flex; align-items:center; gap:8px; padding:10px 14px;
    padding-bottom:calc(10px + env(safe-area-inset-bottom));
    border-top:1px solid var(--line); background:var(--panel); position:sticky; bottom:0;
  }
  form .label{color:var(--green); white-space:nowrap; font-size:12px}
  #cmd{
    flex:1; min-width:0; background:transparent; border:0; outline:none;
    color:var(--fg); font:16px/1.4 inherit; caret-color:var(--green);
  }
  #cmd::placeholder{color:#3d4a40}
  .chips{
    display:flex; gap:6px; overflow-x:auto; padding:8px 14px 0;
    border-top:1px solid var(--line); background:var(--panel);
    scrollbar-width:none; -webkit-overflow-scrolling:touch;
  }
  .chips::-webkit-scrollbar{display:none}
  .chip{
    border:1px solid #24312a; background:#0d120f; color:var(--dim);
    padding:6px 10px; border-radius:999px; font:12px/1 inherit; cursor:pointer;
    white-space:nowrap; min-height:30px;
  }
  .chip:active{border-color:var(--green);color:var(--green)}
  @media (min-width:760px){
    body{max-width:980px;margin:0 auto;border-left:1px solid var(--line);border-right:1px solid var(--line)}
  }
</style>
</head>
<body>
<header>
  <div class="brand"><span class="dot"></span><b>honeycomb</b>
    <span class="ver">v__VERSION__</span></div>
  <div class="live" id="live">connecting…</div>
</header>
<main>
  <div id="out" aria-live="polite"></div>
  <form id="f" autocomplete="off">
    <span class="label">__PROMPT__:~$</span>
    <input id="cmd" name="cmd" placeholder="scan my directories" autocomplete="off"
           autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="send">
  </form>
  <div class="chips" id="chips"></div>
</main>
<script>
(function(){
  "use strict";
  var SIGIL = "__SIGIL__";
  var PROMPT = "__PROMPT__";
  var out = document.getElementById("out");
  var input = document.getElementById("cmd");
  var live = document.getElementById("live");
  var chips = document.getElementById("chips");
  var history = [];
  var hIndex = 0;
  var busy = false;

  function el(tag, cls, text){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function block(){
    var d = el("div", "blk");
    out.appendChild(d);
    return d;
  }
  function scroll(){ out.scrollTop = out.scrollHeight; }

  function printLine(text, cls){
    var d = block();
    d.appendChild(el("span", cls || "", text));
    scroll();
    return d;
  }

  function printPrompt(text){
    var d = block();
    var ps = el("span", "ps");
    ps.appendChild(el("span", "u", PROMPT));
    ps.appendChild(document.createTextNode(":~$ "));
    ps.appendChild(document.createTextNode(text));
    d.appendChild(ps);
    scroll();
  }

  function printResult(data, wallMs){
    var ok = data.ok !== false;
    var d = block();
    var head = el("div", "sigil" + (ok ? "" : " bad"));
    head.textContent = SIGIL + " " + (data.command || data.intent || "noop");
    var tel = data.telemetry || {};
    var ms = (tel.elapsed_ms !== undefined && tel.elapsed_ms !== null) ? tel.elapsed_ms : wallMs.toFixed(1);
    head.appendChild(el("span", "meta", "  ·  " + ms + " ms"));
    d.appendChild(head);

    var summary = data.summary || (data.result && data.result.error) || "(no summary)";
    d.appendChild(el("div", ok ? "ok" : "err", summary));

    if (data.result) {
      var det = el("details");
      det.appendChild(el("summary", "", "raw result"));
      det.appendChild(el("pre", "json", JSON.stringify(data.result, null, 2)));
      d.appendChild(det);
    }
    scroll();
  }

  function run(prompt){
    if (!prompt.trim() || busy) return;
    printPrompt(prompt.trim());
    history.push(prompt.trim());
    hIndex = history.length;
    busy = true;
    var started = performance.now();
    fetch("/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({prompt: prompt.trim()})
    }).then(function(res){
      return res.json().then(function(data){
        if (res.status === 429) {
          printResult({ok:false, intent:"rate-limited", command:"POST /chat",
            summary:"429 rate limited — retry in " + (data.retry_after_seconds || 1) + "s",
            result:data}, performance.now() - started);
          return;
        }
        if (!res.ok && !data.intent) {
          printResult({ok:false, intent:"http-"+res.status, command:"POST /chat",
            summary:data.error || ("HTTP " + res.status), result:data},
            performance.now() - started);
          return;
        }
        printResult(data, performance.now() - started);
      });
    }).catch(function(err){
      printLine("transport error: " + err.message, "err");
    }).then(function(){
      busy = false;
      scroll();
    });
  }

  var QUICK = ["help","scan my directories","audit","cells","status","plan","history","update","chaos","manifest"];
  QUICK.forEach(function(q){
    var b = el("button", "chip", q);
    b.type = "button";
    b.addEventListener("click", function(){ run(q); input.value=""; });
    chips.appendChild(b);
  });

  document.getElementById("f").addEventListener("submit", function(ev){
    ev.preventDefault();
    var value = input.value;
    input.value = "";
    run(value);
  });

  input.addEventListener("keydown", function(ev){
    if (ev.key === "ArrowUp") {
      ev.preventDefault();
      if (hIndex > 0) { hIndex--; input.value = history[hIndex] || ""; }
    } else if (ev.key === "ArrowDown") {
      ev.preventDefault();
      if (hIndex < history.length - 1) { hIndex++; input.value = history[hIndex] || ""; }
      else { hIndex = history.length; input.value = ""; }
    } else if (ev.key === "l" && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      out.innerHTML = "";
    }
  });

  function boot(){
    printLine("honeycomb cloud mcp  ·  v__VERSION__", "muted");
    printLine("architect: Vinny / vinnieboy707 (Founder & CTO)", "muted");
    printLine("real execution only — mock data is refused, not served", "muted");
    fetch("/health").then(function(r){ return r.json(); }).then(function(h){
      live.textContent = ":" + h.port + "  ·  " + h.cells + " cells  ·  " + h.pid;
      printLine("port " + h.port + "  ·  " + h.cells + " cells  ·  vault " +
                h.vault.journal_mode + "  ·  pid " + h.pid, "muted");
      printLine("type help for the implemented capabilities", "muted");
      printLine("", "muted");
    }).catch(function(){
      live.textContent = "offline";
      printLine("server unreachable at /health", "err");
    });
  }
  boot();
  input.focus();
})();
</script>
</body>
</html>
"""


def render_ui(
    version: str = "22.0.0-real-execution",
    server: str = "honeycomb-cloud-mcp",
    sigil: str = "[pickle-rick-c137]",
    port: int = 8080,
    prompt: str = "vinny@gcloud-sovereign",
) -> str:
    """Return the single-page terminal HTML with identity substituted in."""
    return (
        TEMPLATE
        .replace("__VERSION__", version)
        .replace("__SIGIL__", sigil)
        .replace("__PROMPT__", prompt)
    )
