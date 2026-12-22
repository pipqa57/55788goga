import { smooth } from "./course";

const KEYS: Record<string, number> = { ArrowLeft: -1, KeyA: -1, ArrowRight: 1, KeyD: 1 };

/**
 * Left and right, from the arrow keys or from holding either side of the
 * picture. The most recent press wins. Nearer the middle steers more gently.
 */
export function createSteering(surface: HTMLElement) {
  const keys: string[] = [];
  const holds = new Map<number, number>();
  const release = (code: string) => {
    const at = keys.indexOf(code);
    if (at >= 0) keys.splice(at, 1);
  };
  const side = (e: PointerEvent) => {
    const r = surface.getBoundingClientRect();
    const across = ((e.clientX - r.left) / r.width) * 2 - 1;
    return Math.sign(across) * smooth(Math.abs(across), 0.02, 0.42);
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (!(e.code in KEYS) || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    release(e.code);
    keys.push(e.code);
  };
  const onKeyUp = (e: KeyboardEvent) => release(e.code);
  const onDown = (e: PointerEvent) => {
    if (e.button !== 0) return;
    surface.setPointerCapture(e.pointerId);
    holds.delete(e.pointerId);
    holds.set(e.pointerId, side(e));
  };
  const onMove = (e: PointerEvent) => {
    if (holds.has(e.pointerId)) holds.set(e.pointerId, side(e));
  };
  const onUp = (e: PointerEvent) => holds.delete(e.pointerId);
  const clear = () => {
    keys.length = 0;
    holds.clear();
  };

  window.addEventListener("keydown", onKeyDown);
  window.addEventListener("keyup", onKeyUp);
  window.addEventListener("blur", clear);
  surface.addEventListener("pointerdown", onDown);
  surface.addEventListener("pointermove", onMove);
  surface.addEventListener("pointerup", onUp);
  surface.addEventListener("pointercancel", onUp);
  return {
    /** From -1 for hard left to 1 for hard right. */
    read() {
      if (keys.length) return KEYS[keys[keys.length - 1]];
      return [...holds.values()].pop() ?? 0;
    },
    clear,
    dispose() {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", clear);
    },
  };
}
