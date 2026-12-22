import { useEffect, useRef, useState } from "react";
import { createScene, type SceneApi } from "./createScene";
import "./fonts.css";

export default function LighthouseApp() {
  const container = useRef<HTMLDivElement>(null);
  const api = useRef<SceneApi | null>(null);
  const [lit, setLit] = useState(false);
  const [failed, setFailed] = useState(false);
  const [press] = useState(() => (window.matchMedia("(pointer: coarse)").matches ? "Tap" : "Click"));

  useEffect(() => {
    try {
      api.current = createScene(container.current!, setLit);
    } catch (error) {
      console.error(error);
      setFailed(true);
    }
    return () => {
      api.current?.dispose();
      api.current = null;
    };
  }, []);

  return (
    <main className="relative h-dvh w-full overflow-hidden bg-[#0d1518] font-chart text-[#efe9d9]">
      <h1 className="sr-only">Lighthouse on a rocky island in a night storm</h1>
      <div ref={container} className="absolute inset-0" />

      {failed ? (
        <p className="absolute inset-0 grid place-items-center p-8 text-center text-lg">
          This scene needs WebGL. Turn on hardware acceleration or try another browser.
        </p>
      ) : (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col items-center gap-3 px-4 pb-[max(1.5rem,env(safe-area-inset-bottom))]">
          <p
            className="text-center text-[0.9375rem] leading-snug text-balance italic [text-shadow:0_1px_8px_#081013,0_0_3px_#081013]"
            aria-live="polite"
          >
            {lit
              ? `${press} it again to let the storm back in.`
              : `${press} the lighthouse to light the lamp. Drag to look around.`}
          </p>
          <button
            type="button"
            onClick={() => api.current?.toggle()}
            className={`pointer-events-auto min-h-11 cursor-pointer rounded-md px-5 pt-0.5 transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-offset-3 focus-visible:outline-[#ffd48a] ${
              lit ? "bg-[#15252b] text-[#efe9d9] hover:bg-[#203740]" : "bg-[#f3d79c] text-[#14211f] hover:bg-[#ffe7b6]"
            }`}
          >
            {lit ? "Put out the lamp" : "Light the lamp"}
          </button>
        </div>
      )}
    </main>
  );
}
