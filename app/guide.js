// Step-by-step guide for the prototype (from the Porter project, 20 Dec 2026). It rings the next thing to tap,
// says what to do and why in a card with "Step x of N", and moves on by itself when the visitor does it.
// Use it from index.html, after the page's own script:
//
//   <script src="guide.js"></script>
//   <script>
//     Guide.init({
//       reset: () => { /* put the page back at the start: customer view, first screen */ },
//       steps: [
//         { el: "#next", text: "Tap the blue \"Pay\" button", why: "One short line on what this shows.", done: () => step >= 1 },
//         { el: "#next", text: "Tap it until the slot passes", why: "...", done: () => t >= 4, count: () => `${t} of 4 taps` },
//         { el: "#viewtoggle", text: "Flip this switch to the <Company> team view", why: "...", done: () => !document.getElementById("team").hidden },
//         { el: ".verify", text: "Every number links to its SQL and CSV here", why: "Tap \"Guide me\" any time to go again.", finish: true },
//       ],
//     });
//   </script>
//
// `el` is a CSS selector for what to tap; `done()` reads the page's own state and is checked after every tap or change.
// The last step has `finish: true`. The header needs <button class="btn btn-accent" id="g-start">Guide me</button>.
// It starts by itself on a first visit (closing the intro card if it is open), never for automated browsers, and calls
// window.track() if the page has it. Colours come from the page's CSS variables (--accent, --panel, --text ...).
(() => {
  const css = `
    #g-ring, #guide { --g: var(--accent, var(--blue, #1a56f0)); }
    #g-ring { position: fixed; z-index: 40; pointer-events: none; border: 3px solid var(--g); border-radius: 12px; box-shadow: 0 0 0 9999px rgba(0,0,0,.28); display: none; }
    @media (prefers-reduced-motion: no-preference) { #g-ring { animation: gring 1.6s ease-in-out infinite; transition: top .25s, left .25s, width .25s, height .25s; } }
    @keyframes gring { 0%, 100% { border-color: var(--g); } 50% { border-color: #ffd23f; } }
    #guide { position: fixed; z-index: 41; width: min(340px, calc(100vw - 24px)); background: var(--panel, #fff); color: var(--text, #1c1c1c); border: 2px solid var(--g); border-radius: 12px; padding: 12px 14px; box-shadow: 0 10px 30px rgba(0,0,0,.35); display: none; font-family: inherit; }
    #guide::before { content: ""; position: absolute; left: var(--ax, 50%); width: 14px; height: 14px; background: var(--panel, #fff); border: 2px solid var(--g); transform: translateX(-50%) rotate(45deg); }
    #guide.below::before { top: -9px; border-right: 0; border-bottom: 0; }
    #guide.above::before { bottom: -9px; border-left: 0; border-top: 0; }
    #guide.center::before { display: none; }
    #guide .g-top { display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: var(--text-2, #5d6168); margin-bottom: 4px; }
    #guide .g-top b { color: var(--g); }
    #guide .g-text { margin: 0; font-size: 15px; font-weight: 600; }
    #guide .g-why { margin: 4px 0 0; font-size: 13px; color: var(--text-2, #5d6168); }
    #guide .g-dots { display: flex; gap: 4px; margin-top: 10px; }
    #guide .g-dots i { flex: 1; height: 4px; border-radius: 2px; background: var(--line, #e1e3e8); }
    #guide .g-dots i.on { background: var(--g); }
    #guide .g-act { margin-top: 10px; }
    #guide .g-act:empty { display: none; }
    #guide .g-link { background: none; border: 0; padding: 0; color: var(--text-2, #5d6168); text-decoration: underline; cursor: pointer; font: inherit; font-size: 12px; }
    #guide .g-done { border: 0; border-radius: 6px; padding: 8px 14px; font: 600 14px/1.2 inherit; font-family: inherit; background: var(--g); color: #fff; cursor: pointer; }`;

  let steps = [], reset = () => {}, i = -1, ring, box;
  const track = (...a) => (window.track || (() => {}))(...a);
  const q = (sel) => document.querySelector(sel);

  function place() {
    if (i < 0) return;
    const target = q(steps[i].el);
    if (!target || !target.offsetWidth) {   // nothing to point at: card at the bottom centre
      ring.style.display = "none"; box.className = "center";
      Object.assign(box.style, { top: "auto", bottom: "16px", left: `${(innerWidth - box.offsetWidth) / 2}px` });
      return;
    }
    const r = target.getBoundingClientRect(), pad = 6, w = box.offsetWidth, h = box.offsetHeight;
    Object.assign(ring.style, { display: "block", top: `${r.top - pad}px`, left: `${r.left - pad}px`, width: `${r.width + 2 * pad}px`, height: `${r.height + 2 * pad}px` });
    const left = Math.min(Math.max(12, r.left + r.width / 2 - w / 2), innerWidth - w - 12);
    const below = r.bottom + pad + 14 + h < innerHeight || r.top - pad - 14 - h < 0;
    box.className = below ? "below" : "above";
    Object.assign(box.style, { bottom: "auto", left: `${left}px`, top: `${below ? r.bottom + pad + 14 : r.top - pad - 14 - h}px` });
    box.style.setProperty("--ax", `${Math.min(Math.max(18, r.left + r.width / 2 - left), w - 18)}px`);
  }

  function show() {
    const s = steps[i];
    box.querySelector(".g-count").textContent = `Step ${i + 1} of ${steps.length}` + (s.count ? ` · ${s.count()}` : "");
    box.querySelector(".g-text").textContent = s.text;
    box.querySelector(".g-why").textContent = s.why || "";
    box.querySelector(".g-act").innerHTML = s.finish ? '<button class="g-done">Finish</button>' : "";
    if (s.finish) box.querySelector(".g-done").onclick = stop;
    box.querySelector(".g-dots").innerHTML = steps.map((_, n) => `<i class="${n <= i ? "on" : ""}"></i>`).join("");
    box.style.display = "block";
    q(s.el)?.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    place(); setTimeout(place, 350);
  }

  function check() {
    if (i < 0) return;
    let moved = false;
    while (i < steps.length - 1 && steps[i].done && steps[i].done()) { i++; moved = true; }
    if (moved) track("step_done", { step: `guide_${i + 1}` });
    show();
  }

  function start() { if (!steps.length) return; reset(); i = 0; show(); track("feature_used", { feature: "guide_start" }); }
  function stop() { i = -1; box.style.display = "none"; ring.style.display = "none"; }

  window.Guide = {
    init(opts) {
      steps = opts.steps; reset = opts.reset || reset;
      document.head.insertAdjacentHTML("beforeend", `<style>${css}</style>`);
      document.body.insertAdjacentHTML("beforeend", `<div id="g-ring" aria-hidden="true"></div>
        <div id="guide" role="dialog" aria-label="Guide" aria-live="polite">
          <div class="g-top"><b class="g-count"></b><button class="g-link" id="g-skip">Close guide</button></div>
          <p class="g-text"></p><p class="g-why"></p><div class="g-act"></div><div class="g-dots"></div>
        </div>`);
      ring = document.getElementById("g-ring"); box = document.getElementById("guide");
      document.getElementById("g-skip").onclick = stop;
      const btn = document.getElementById("g-start");
      if (btn) btn.onclick = start;
      // The page re-renders after a tap or change; check the step two frames later.
      ["click", "change"].forEach((ev) => document.addEventListener(ev, (e) => {
        if (!e.target.closest("#guide, #g-start")) requestAnimationFrame(() => requestAnimationFrame(check));
      }));
      addEventListener("scroll", () => requestAnimationFrame(place), { passive: true });
      addEventListener("resize", () => requestAnimationFrame(place));
      if (!navigator.webdriver && !localStorage.getItem("guideSeen")) {
        localStorage.setItem("guideSeen", "1");
        // The guide comes first on a first visit: close the intro card if the page opened it (it stays on its button).
        setTimeout(() => { const intro = document.getElementById("intro"); if (intro && intro.open) intro.close(); start(); }, 600);
      }
    },
    start, stop,
    state: () => ({ i, steps }),   // for tools/guide-test.mjs
  };
})();
