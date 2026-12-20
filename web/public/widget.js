/* Verity receptionist widget. Fictional businesses, fake data.
 * <script src="https://YOUR-VERITY-HOST/widget.js" data-receptionist="rcp_pub_..." async></script>
 * Adds a floating button; the conversation opens in an iframe from the Verity host. The host only lets
 * sites listed in the receptionist's allowed_origins load the config or frame the conversation. */
(function () {
  var me = document.currentScript;
  if (!me) return;
  var id = me.getAttribute("data-receptionist");
  var host = new URL(me.src).origin;
  if (!id || !/^rcp_pub_[a-z0-9_]{4,40}$/.test(id)) return;
  fetch(host + "/api/widget/" + id).then(function (r) {
    if (!r.ok) throw new Error("widget not allowed here");
    return r.json();
  }).then(function (cfg) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Talk to " + cfg.name;
    btn.setAttribute("aria-haspopup", "dialog");
    btn.style.cssText = "position:fixed;right:20px;bottom:20px;z-index:2147483000;border:0;border-radius:999px;" +
      "padding:14px 20px;font:600 15px system-ui,sans-serif;color:#fff;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.2);" +
      "background:" + cfg.theme.primary;
    var frame = null;
    btn.onclick = function () {
      if (frame) { frame.remove(); frame = null; btn.textContent = "Talk to " + cfg.name; return; }
      frame = document.createElement("iframe");
      frame.src = host + cfg.embed_url;
      frame.title = cfg.name + ", AI receptionist for " + cfg.business + " (fictional)";
      frame.allow = "microphone";
      frame.style.cssText = "position:fixed;right:20px;bottom:84px;width:min(420px,calc(100vw - 40px));height:min(640px,calc(100vh - 120px));" +
        "border:1px solid #ddd;border-radius:18px;z-index:2147483000;background:#fff;box-shadow:0 10px 40px rgba(0,0,0,.25)";
      document.body.appendChild(frame);
      btn.textContent = "Close";
    };
    document.body.appendChild(btn);
  }).catch(function () { /* not allowed on this site: show nothing */ });
})();
