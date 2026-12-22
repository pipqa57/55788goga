import { useEffect, useRef, useState } from "react";
import { createScene, type SceneApi } from "./createScene";

export default function VillageApp() {
  const container = useRef<HTMLDivElement>(null);
  const api = useRef<SceneApi | null>(null);
  const [lit, setLit] = useState(false);
  const [failed, setFailed] = useState(false);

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
    <main className="relative h-dvh w-full overflow-hidden bg-[#151d40] text-[#f6ead6]">
      <h1 className="sr-only">Snowy village with a Christmas tree</h1>
      <div ref={container} className="absolute inset-0" />

      {failed ? (
        <p className="absolute inset-0 grid place-items-center p-8 text-center text-lg">
          This scene needs WebGL. Turn on hardware acceleration or try another browser.
        </p>
      ) : (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col items-center gap-3 px-4 pb-[max(1.5rem,env(safe-area-inset-bottom))]">
          <p className="text-center text-sm [text-shadow:0_1px_6px_#10173a,0_0_2px_#10173a]" aria-live="polite">
            {lit ? "Click the tree again for more fireworks" : "Click the tree to light it. Drag to look around."}
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => api.current?.celebrate()}
              className="pointer-events-auto min-h-11 cursor-pointer rounded-lg bg-[#f6ead6] px-5 font-medium text-[#232747] transition-colors hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ffc061]"
            >
              {lit ? "More fireworks" : "Light the tree"}
            </button>
            {lit && (
              <button
                type="button"
                onClick={() => api.current?.lightsOff()}
                className="pointer-events-auto min-h-11 cursor-pointer rounded-lg bg-[#232747] px-5 font-medium text-[#f6ead6] transition-colors hover:bg-[#333a66] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ffc061]"
              >
                Lights off
              </button>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
