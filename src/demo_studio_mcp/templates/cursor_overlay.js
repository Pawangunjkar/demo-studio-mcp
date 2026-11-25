/* Visible cursor for scripted web recordings. Injected with add_init_script. */
(function () {
  if (window.__demoCursor) return;
  const cursor = document.createElement("div");
  cursor.id = "demo-studio-cursor";
  cursor.style.cssText = "position:fixed;left:0;top:0;width:18px;height:18px;border-radius:50%;background:#6366F1;box-shadow:0 0 0 4px rgba(34,211,238,.45);z-index:2147483646;pointer-events:none;transform:translate(-4px,-4px);transition:left 400ms cubic-bezier(.4,0,.2,1),top 400ms cubic-bezier(.4,0,.2,1)";
  const ripple = document.createElement("div");
  ripple.style.cssText = "position:fixed;width:36px;height:36px;border:2px solid #22D3EE;border-radius:50%;z-index:2147483645;pointer-events:none;opacity:0";
  const caret = document.createElement("div");
  caret.style.cssText = "position:fixed;width:2px;height:18px;background:#F8FAFC;z-index:2147483646;pointer-events:none;opacity:0";
  function mount() {
    if (!document.body) return;
    document.body.appendChild(cursor);
    document.body.appendChild(ripple);
    document.body.appendChild(caret);
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);
  let x = 40, y = 40;
  window.__demoCursor = {
    moveTo(nx, ny) {
      x = nx; y = ny;
      cursor.style.left = nx + "px";
      cursor.style.top = ny + "px";
      caret.style.left = (nx + 14) + "px";
      caret.style.top = (ny - 8) + "px";
      return new Promise((resolve) => setTimeout(resolve, 420));
    },
    click() {
      ripple.style.left = (x - 9) + "px";
      ripple.style.top = (y - 9) + "px";
      ripple.animate([{opacity: 0.9, transform: "scale(.4)"}, {opacity: 0, transform: "scale(1.4)"}], {duration: 420});
    },
    typePulse(on) {
      caret.style.opacity = on ? "1" : "0";
    }
  };
})();
