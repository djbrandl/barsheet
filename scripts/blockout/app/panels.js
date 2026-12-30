// Resizable panels: the timeline's height, the audio lane's height and the chat panel's width.
// Each size is remembered in localStorage (per browser) and published as a CSS variable on <html>,
// so the stylesheet and the floating popovers follow it. Double-click a handle to go back to the default.

const KEY = 'cc-panel-sizes';
let saved = {};
try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch {}

/** The remembered size `name` (px), or `def` when it was never set (or was reset). */
export function panelSize(name, def = null) {
  const v = saved[name];
  return typeof v === 'number' && isFinite(v) ? v : def;
}

/** Remember size `name` (null forgets it, back to the default). */
export function setPanelSize(name, v) {
  if (v == null) delete saved[name]; else saved[name] = Math.round(v);
  try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch {}
}

/**
 * A drag handle on `el`'s edge. `axis` 'y' drags up/down, 'x' left/right. `onDrag(dx, dy, start)` gets the
 * pointer's move since the press and whatever `onStart()` returned; `onEnd()` runs on release and `onReset()`
 * on a double-click.
 */
export function resizeHandle(el, { axis = 'y', edge = 'top', title, onStart, onDrag, onEnd, onReset }) {
  const grip = document.createElement('div');
  grip.className = `cc-resize cc-resize--${edge}`;
  grip.setAttribute('role', 'separator');
  grip.setAttribute('aria-orientation', axis === 'y' ? 'horizontal' : 'vertical');
  if (title) grip.title = title;
  let drag = null;
  grip.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    grip.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, start: onStart?.() };
    grip.classList.add('is-dragging');
    document.body.classList.add(axis === 'y' ? 'is-resizing-y' : 'is-resizing-x');
  });
  grip.addEventListener('pointermove', (e) => {
    if (!drag) return;
    onDrag(e.clientX - drag.x, e.clientY - drag.y, drag.start);
  });
  const end = () => {
    if (!drag) return;
    drag = null;
    grip.classList.remove('is-dragging');
    document.body.classList.remove('is-resizing-y', 'is-resizing-x');
    onEnd?.();
  };
  grip.addEventListener('pointerup', end);
  grip.addEventListener('pointercancel', end);
  grip.addEventListener('dblclick', (e) => { e.preventDefault(); onReset?.(); });
  el.append(grip);
  return grip;
}
