import { useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { createGame, readBest, type Game, type Phase, type Result } from "./sled/createGame";
import { GIFT_POINTS } from "./sled/run";
import { cn } from "./utils/cn";

const SOUND = "toboggan-sound";
const number = (n: number) => n.toLocaleString("en-US");
const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Paper gift tag on a red string, hung from the top edge of the picture. */
function Tag({ ref, string, className, children }: {
  ref?: Ref<HTMLDivElement>;
  /** Tailwind height of the visible string. */
  string: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div ref={ref} className="flex origin-top flex-col items-center drop-shadow-[0_5px_8px_rgb(27_46_67/0.3)]">
      <span className={cn("relative z-10 -mb-3.5 w-0.5 bg-lacquer", string)} />
      <div className={cn("tag bg-paper", className)}>{children}</div>
    </div>
  );
}

function Action({ quiet, focus, onClick, children }: {
  quiet?: boolean;
  /** Takes keyboard focus as soon as it appears. */
  focus?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (focus) button.current?.focus({ preventScroll: true });
  }, [focus]);
  return (
    <button
      ref={button}
      type="button"
      onClick={onClick}
      className={cn(
        "pointer-events-auto min-h-12 cursor-pointer rounded-md px-7 text-lg font-semibold transition-colors",
        "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-ink",
        quiet ? "bg-ink/10 text-ink hover:bg-ink/20" : "bg-lacquer text-paper hover:bg-lacquer-deep",
      )}
    >
      {children}
    </button>
  );
}

const corner =
  "pointer-events-auto flex h-11 cursor-pointer items-center justify-center gap-2 rounded-md bg-paper font-semibold text-ink shadow-[0_3px_6px_rgb(27_46_67/0.25)] transition-colors hover:bg-[#e6edf5] focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-ink";

export default function App() {
  const stage = useRef<HTMLDivElement>(null);
  const game = useRef<Game | null>(null);
  const tag = useRef<HTMLDivElement>(null);
  const score = useRef<HTMLSpanElement>(null);
  const gifts = useRef<HTMLSpanElement>(null);
  const speed = useRef<HTMLSpanElement>(null);
  const pops = useRef<HTMLDivElement>(null);
  const [phase, setPhase] = useState<Phase>("ready");
  const [result, setResult] = useState<Result | null>(null);
  const [best] = useState(readBest);
  const [restarts, setRestarts] = useState(0);
  const [failed, setFailed] = useState(false);
  const [touch] = useState(() => window.matchMedia("(pointer: coarse)").matches);
  const [sound, setSound] = useState(() => {
    try {
      return localStorage.getItem(SOUND) !== "off";
    } catch {
      return true;
    }
  });
  const firstSound = useRef(sound);

  useEffect(() => {
    let before: Phase = "ready";
    let streak: { pop: HTMLElement; total: number; at: number } | null = null;
    try {
      game.current = createGame(stage.current!, {
        phase(next, summary) {
          if (next === "running" && before !== "ready" && before !== "paused") setRestarts((n) => n + 1);
          before = next;
          setPhase(next);
          setResult(summary ?? null);
        },
        // Written straight to the page: this runs on every frame
        tick(points, caught, kmh) {
          if (score.current) score.current.textContent = number(points);
          if (gifts.current) gifts.current.textContent = String(caught);
          if (speed.current) speed.current.textContent = `${Math.round(kmh)} km/h`;
        },
        caught(x, y) {
          // Gifts caught in quick succession add up in one label
          const again = streak && performance.now() - streak.at < 750 ? streak : null;
          again?.pop.remove();
          const total = (again?.total ?? 0) + GIFT_POINTS;
          const pop = document.createElement("span");
          pop.textContent = `+${total}`;
          pop.className =
            "absolute text-3xl font-bold text-lacquer [paint-order:stroke] [-webkit-text-stroke:5px_var(--color-paper)]";
          pop.style.left = `${x}px`;
          pop.style.top = `${y}px`;
          pops.current?.append(pop);
          streak = { pop, total, at: performance.now() };
          const rise = calm() ? "-120%" : "-260%";
          void pop.animate(
            [
              { opacity: again ? 1 : 0, transform: `translate(-50%, -70%) scale(${again ? 1.25 : 0.6})` },
              { opacity: 1, transform: "translate(-50%, -120%) scale(1)", offset: 0.18 },
              { opacity: 1, offset: 0.6 },
              { opacity: 0, transform: `translate(-50%, ${rise}) scale(1)` },
            ],
            { duration: 800, easing: "ease-out" },
          ).finished.catch(() => undefined).then(() => pop.remove());
          if (!calm()) {
            tag.current?.animate(
              ["none", "rotate(5deg)", "rotate(-3.5deg)", "rotate(1.5deg)", "none"].map((transform) => ({ transform })),
              { duration: 620, easing: "ease-out" },
            );
          }
        },
      }, firstSound.current);
    } catch (error) {
      console.error(error);
      setFailed(true);
    }
    return () => {
      game.current?.dispose();
      game.current = null;
    };
  }, []);

  const toggleSound = () => {
    const next = !sound;
    setSound(next);
    game.current?.setSound(next);
    try {
      localStorage.setItem(SOUND, next ? "on" : "off");
    } catch {
      // The choice then lasts for this visit only
    }
  };
  const start = () => game.current?.start();

  if (failed) {
    return (
      <main className="grid h-dvh place-items-center bg-[#cddceb] p-8 text-center font-poster text-lg text-ink">
        This game needs WebGL. Turn on hardware acceleration or try another browser.
      </main>
    );
  }

  return (
    <main className="relative h-dvh w-full overflow-hidden bg-[#cddceb] font-poster text-ink select-none [-webkit-touch-callout:none]">
      <h1 className="sr-only">Toboggan, a sledding game</h1>
      <div ref={stage} className="absolute inset-0" />
      {restarts > 0 && <div key={restarts} className="pointer-events-none absolute inset-0 animate-wipe bg-[#e6eef6]" />}
      <div ref={pops} className="pointer-events-none absolute inset-0" aria-hidden="true" />

      <div className="pointer-events-none absolute inset-0 flex flex-col">
        <header className="flex items-start justify-between px-[max(1rem,env(safe-area-inset-left))] sm:px-6">
          <div className={cn("transition-opacity duration-300", phase !== "running" && "invisible opacity-0")}>
            <Tag ref={tag} string="h-8" className="min-w-38 px-4 pt-6 pb-3 sm:min-w-44">
              <p className="text-sm leading-none font-medium">Score</p>
              <span ref={score} className="block text-4xl leading-tight font-bold tabular-nums sm:text-[2.75rem]">0</span>
              <p className="flex items-center gap-1.5 font-medium tabular-nums">
                <svg viewBox="0 0 20 20" className="size-4.5 text-lacquer" aria-hidden="true">
                  <path fill="currentColor" d="M2 7h7v3H2zM11 7h7v3h-7zM3 11h6v7H3zM11 11h6v7h-6z" />
                  <path fill="none" stroke="currentColor" strokeWidth="1.7" d="M10 6.5C8.6 3 4.6 1.8 4.6 4.3c0 1.7 2.7 2.2 5.4 2.2 2.7 0 5.4-.5 5.4-2.200C15.4 1.8 11.4 3 10 6.500Z" />
                </svg>
                <span ref={gifts}>0</span>
                <span className="sr-only">gifts</span>
                <span ref={speed} className="ml-auto pl-4">0 km/h</span>
              </p>
            </Tag>
          </div>
          <div className="flex gap-2 pt-4">
            {phase === "running" && (
              <button type="button" onClick={start} className={cn(corner, "px-4")}>
                Restart
              </button>
            )}
            <button
              type="button"
              onClick={toggleSound}
              aria-label={sound ? "Turn sound off" : "Turn sound on"}
              className={cn(corner, "w-11")}
            >
              <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path fill="currentColor" d="M4 9.500v5h3.500L12 18.500v-13L7.5 9.500z" />
                {sound ? <path d="M15.5 9a4.2 4.2 0 0 1 0 6M18 6.500a7.8 7.8 0 0 1 0 11" /> : <path d="m16 9.5 5 5m0-5-5 5" />}
              </svg>
            </button>
          </div>
        </header>

        {phase === "ready" && (
          <div className="mt-auto flex flex-col items-center gap-4 px-6 pb-[max(2rem,env(safe-area-inset-bottom))] text-center landscape:flex-row landscape:gap-6 landscape:pl-[7vw] landscape:text-left short:gap-5 short:pb-3 tall:landscape:pb-[6vh]">
            <p className="max-w-sm text-lg leading-snug font-medium text-balance landscape:order-2 short:max-w-[37vw] short:text-base short:leading-tight">
              {touch ? "Hold the left or right side of the screen to steer." : "Steer with the left and right arrow keys."}{" "}
              Dodge the trees and rocks, and catch the gifts.
              {best > 0 && ` Your best score is ${number(best)}.`}
            </p>
            <Action onClick={start}>Start</Action>
          </div>
        )}
      </div>

      {(phase === "paused" || phase === "over") && (
        <div
          className={cn(
            "pointer-events-none absolute inset-x-0 top-0 flex justify-center",
            phase === "over" && "landscape:justify-start landscape:pl-[13vw]",
          )}
        >
          <div className="origin-top animate-drop" role="dialog" aria-labelledby="notice">
            {phase === "paused" ? (
              <Tag string="h-14 tall:h-20" className="flex flex-col items-stretch gap-3 px-9 pt-8 pb-7 text-center">
                <h2 id="notice" className="mb-1 text-4xl font-bold">Paused</h2>
                <Action focus onClick={() => game.current?.resume()}>Continue</Action>
                <Action quiet onClick={start}>Restart</Action>
              </Tag>
            ) : (
              result && (
                <Tag string="h-9 tall:h-16" className="flex min-w-60 flex-col items-center px-7 pt-8 pb-6 text-center tall:min-w-72 tall:px-9">
                  <h2 id="notice" className="text-lg font-medium">
                    {result.hit === "fir" ? "You hit a tree" : "You hit a rock"}
                  </h2>
                  <p className="text-6xl leading-none font-bold tabular-nums tall:text-7xl">{number(result.score)}</p>
                  <p className="mt-2 text-lg font-medium tabular-nums">
                    {number(result.metres)} m and {result.gifts} {result.gifts === 1 ? "gift" : "gifts"}
                  </p>
                  <p className={cn("mb-4 font-medium tabular-nums", result.record && "text-lacquer")}>
                    {result.record ? "A new best score" : `Your best is ${number(result.best)}`}
                  </p>
                  <Action focus onClick={start}>Restart</Action>
                </Tag>
              )
            )}
          </div>
        </div>
      )}
    </main>
  );
}
