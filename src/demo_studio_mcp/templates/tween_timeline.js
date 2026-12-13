/*
 * Small deterministic timeline for frame-by-frame capture: every value is a pure function of the time asked for.
 * Part of demo-studio-mcp (MIT). Supports what the templates use: to / from / fromTo on opacity, x, y, xPercent,
 * scale, scaleX and strokeDashoffset, with power1-3 easing, stagger, repeat and yoyo.
 */
(function () {
  "use strict";
  const BASE = {opacity: 1, x: 0, y: 0, xPercent: 0, scale: 1, scaleX: 1, strokeDashoffset: 0};
  const TRANSFORMS = ["x", "y", "xPercent", "scale", "scaleX"];

  function easing(name) {
    const match = /^power([1-3])\.(out|inOut)$/.exec(name || "power1.out");
    if (!match) throw new Error("unsupported ease: " + name);
    const n = Number(match[1]) + 1;
    if (match[2] === "out") return (p) => 1 - Math.pow(1 - p, n);
    return (p) => (p < 0.5 ? Math.pow(2 * p, n) / 2 : 1 - Math.pow(2 * (1 - p), n) / 2);
  }

  function elements(target) {
    if (typeof target === "string") return Array.from(document.querySelectorAll(target));
    return target instanceof Element ? [target] : [];
  }

  window.demoTimeline = function () {
    const tracks = new Map(); // element -> {prop: [tween, ...] in start order}
    let end = 0;

    function current(el, prop) {
      if (TRANSFORMS.includes(prop)) return BASE[prop];
      const value = parseFloat(getComputedStyle(el)[prop]);
      return Number.isFinite(value) ? value : BASE[prop];
    }

    function valueAt(list, t) {
      let value = list[0].from; // before the first tween starts, from/fromTo already show their start value
      for (const tween of list) {
        if (t < tween.start) break;
        let local = (t - tween.start) / tween.duration;
        let turn = Math.floor(local);
        if (turn > tween.repeat || local >= tween.repeat + 1) { turn = tween.repeat; local = 1; } else { local -= turn; }
        const p = tween.yoyo && turn % 2 === 1 ? 1 - local : local;
        value = tween.from + (tween.to - tween.from) * tween.ease(p);
      }
      return value;
    }

    function add(target, fromVars, toVars, at) {
      const vars = toVars || fromVars;
      const start = at === undefined ? end : at;
      const duration = vars.duration === undefined ? 0.5 : vars.duration;
      const repeat = vars.repeat || 0;
      const ease = easing(vars.ease);
      const found = elements(target);
      found.forEach((el, index) => {
        const props = tracks.get(el) || {};
        tracks.set(el, props);
        const origin = vars.transformOrigin || (fromVars && fromVars.transformOrigin);
        if (origin) {
          if (el instanceof SVGElement) el.style.transformBox = "fill-box";
          el.style.transformOrigin = origin;
        }
        const begin = start + index * (vars.stagger || 0);
        Object.keys(BASE).forEach((prop) => {
          if (!(prop in vars) && !(fromVars && prop in fromVars)) return;
          const list = props[prop] || (props[prop] = []);
          const before = list.length ? valueAt(list, begin) : current(el, prop);
          list.push({
            start: begin, duration: Math.max(duration, 1e-6), repeat: repeat, yoyo: Boolean(vars.yoyo), ease: ease,
            from: fromVars && prop in fromVars ? fromVars[prop] : before,
            to: toVars && prop in toVars ? toVars[prop] : before
          });
          list.sort((a, b) => a.start - b.start);
        });
      });
      end = Math.max(end, start + duration * (repeat + 1) + Math.max(0, found.length - 1) * (vars.stagger || 0));
      render(0);
    }

    function render(t) {
      tracks.forEach((props, el) => {
        const now = {};
        Object.keys(props).forEach((prop) => { now[prop] = valueAt(props[prop], t); });
        if ("opacity" in now) el.style.opacity = String(now.opacity);
        if ("strokeDashoffset" in now) el.style.strokeDashoffset = String(now.strokeDashoffset);
        if (TRANSFORMS.some((prop) => prop in now)) {
          const v = Object.assign({}, BASE, now);
          el.style.transform = "translate(" + v.xPercent + "%, 0) translate(" + v.x + "px, " + v.y + "px) scale("
            + v.scale * v.scaleX + ", " + v.scale + ")";
        }
      });
    }

    return {
      to: (target, vars, at) => add(target, null, vars, at),
      from: (target, vars, at) => add(target, vars, null, at),
      fromTo: (target, fromVars, toVars, at) => add(target, fromVars, toVars, at),
      duration: () => end,
      pause: (t) => render(Math.max(0, t))
    };
  };
})();
