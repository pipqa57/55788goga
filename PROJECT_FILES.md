# Дерево файлов

```text
client/package.json
server/package.json
.gitignore
client/index.html
client/postcss.config.js
client/src/App.tsx
client/src/games/crash/engine.ts
client/src/games/crash/logic.ts
client/src/games/crash/scene.tsx
client/src/games/crash/ui.tsx
client/src/games/dice/engine.ts
client/src/games/dice/logic.ts
client/src/games/dice/scene.tsx
client/src/games/dice/ui.tsx
client/src/games/mines/engine.ts
client/src/games/mines/logic.ts
client/src/games/mines/scene.tsx
client/src/games/mines/ui.tsx
client/src/games/roulette/engine.ts
client/src/games/roulette/logic.ts
client/src/games/roulette/scene.tsx
client/src/games/roulette/ui.tsx
client/src/games/slots/engine.ts
client/src/games/slots/logic.ts
client/src/games/slots/scene.tsx
client/src/games/slots/ui.tsx
client/src/games/wheel/engine.ts
client/src/games/wheel/logic.ts
client/src/games/wheel/scene.tsx
client/src/games/wheel/ui.tsx
client/src/hooks/useWebGL.ts
client/src/lib/api.ts
client/src/lib/games.ts
client/src/lib/socket.ts
client/src/lib/sound.ts
client/src/lib/types.ts
client/src/main.tsx
client/src/pages/Auth.tsx
client/src/pages/Game.tsx
client/src/pages/History.tsx
client/src/pages/Home.tsx
client/src/store/useStore.ts
client/src/styles/index.css
client/src/three/game-scene.tsx
client/tailwind.config.js
client/tsconfig.json
client/vite.config.ts
server/FAIRNESS.md
server/src/fairness.ts
server/src/index.ts
server/test/smoke.ts
server/tsconfig.json
shared/types.ts
tools/build_source_bundle.py
README.md
```

## client/package.json

````
{
  "name": "dragon-demo-client",
  "version": "1.0.0",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "vite --host 0.0.0.0",
    "build": "tsc -b && vite build",
    "preview": "vite preview --host 0.0.0.0"
  },
  "dependencies": {
    "@react-three/drei": "^9.117.3",
    "@react-three/fiber": "^8.17.10",
    "@react-three/postprocessing": "^2.16.3",
    "@react-three/rapier": "^1.5.0",
    "framer-motion": "^11.15.0",
    "howler": "^2.2.4",
    "postprocessing": "^6.36.4",
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "react-router-dom": "^6.28.0",
    "socket.io-client": "^4.8.1",
    "three": "^0.170.0",
    "zustand": "^5.0.2"
  },
  "devDependencies": {
    "@types/howler": "^2.2.12",
    "@types/react": "^18.3.18",
    "@types/react-dom": "^18.3.5",
    "@types/three": "^0.170.0",
    "@vitejs/plugin-react": "^4.3.4",
    "autoprefixer": "^10.4.20",
    "postcss": "^8.4.49",
    "tailwindcss": "^3.4.17",
    "typescript": "~5.7.2",
    "vite": "^5.4.11"
  }
}
````

## server/package.json

````
{
  "name": "virtual-casino-server",
  "version": "1.0.0",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "tsx watch src/index.ts",
    "start": "tsx src/index.ts",
    "build": "tsc --noEmit",
    "test": "tsx test/smoke.ts"
  },
  "dependencies": {
    "better-sqlite3": "^11.8.1",
    "cors": "^2.8.5",
    "express": "^4.21.2",
    "jsonwebtoken": "^9.0.2",
    "socket.io": "^4.8.1"
  },
  "devDependencies": {
    "@types/better-sqlite3": "^7.6.12",
    "@types/cors": "^2.8.17",
    "@types/express": "^4.17.21",
    "@types/jsonwebtoken": "^9.0.8",
    "@types/node": "^22.13.10",
    "socket.io-client": "^4.8.1",
    "tsx": "^4.19.3",
    "typescript": "^5.8.2"
  }
}
````

## .gitignore

````
**/node_modules/
**/dist/
**/*.tsbuildinfo
server/*.sqlite
server/*.sqlite-shm
server/*.sqlite-wal
.env
````

## client/index.html

````
<!doctype html>
<html lang="ru">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="theme-color" content="#090b14" />
    <title>Dragon Demo • игровая площадка</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
````

## client/postcss.config.js

````
export default { plugins: { tailwindcss: {}, autoprefixer: {} } };
````

## client/src/App.tsx

````
import { useEffect, useState } from 'react';
import { Link, NavLink, Route, Routes } from 'react-router-dom';
import { AnimatePresence } from 'framer-motion';
import { games } from './lib/games';
import { request } from './lib/api';
import { connectSocket, disconnectSocket } from './lib/socket';
import { useStore, type User } from './store/useStore';
import type { FeedItem, Leader } from './lib/types';
import Home from './pages/Home';
import Auth from './pages/Auth';
import Game from './pages/Game';
import History from './pages/History';

function Live({ feed, leaders }: { feed: FeedItem[]; leaders: Leader[] }) {
  return <aside className="live"><div className="live-title"><span>Лента раундов</span><span className="tiny muted"><i className="dot" />LIVE</span></div><p className="muted tiny">Завершённые демо-раунды</p>{feed.length === 0 ? <div className="empty">Пока нет новых событий. Сыграйте раунд, чтобы увидеть его здесь.</div> : feed.map((item, i) => <div className="feed-item" key={`${item.username}-${i}`}><div className="feed-row"><strong>{item.username}</strong><span className={item.payout > 0 ? 'feed-win' : 'muted'}>{item.payout > 0 ? `+${item.payout}` : '0'}</span></div><div className="muted tiny" style={{marginTop:6}}>{games.find(g => g.id === item.game)?.label ?? item.game} · ставка {item.bet}</div></div>)}<div className="nav-sep" /><div className="live-title">Лидеры</div>{leaders.length === 0 ? <div className="empty">Пока нет выигрышей.</div> : leaders.slice(0, 5).map((l, i) => <div className="feed-item feed-row" key={l.username}><span>{i + 1}. {l.username}</span><span className="feed-win">{l.totalPayout}</span></div>)}</aside>;
}
export default function App() {
  const token = useStore(s => s.token), user = useStore(s => s.user), setUser = useStore(s => s.setUser), logout = useStore(s => s.logout);
  const sound = useStore(s => s.sound), toggleSound = useStore(s => s.toggleSound);
  const [feed, setFeed] = useState<FeedItem[]>([]), [leaders, setLeaders] = useState<Leader[]>([]);
  useEffect(() => {
    if (!token) { setFeed([]); setLeaders([]); return; }
    const socket = connectSocket(token);
    socket.on('game:finished', (item: FeedItem) => setFeed(previous => [item, ...previous].slice(0, 12)));
    socket.on('leaderboard:update', (data: { leaders: Leader[] }) => setLeaders(data.leaders));
    socket.on('balance:update', (data: { balance: number }) => { const current = useStore.getState().user; if (current) setUser({ ...current, balance: data.balance }); });
    void request<{ user: User }>('/me').then(data => setUser(data.user)).catch(() => {});
    void request<{ leaders: Leader[] }>('/leaderboard').then(data => setLeaders(data.leaders)).catch(() => {});
    return () => disconnectSocket();
  }, [token, setUser]);
  return <div className="app"><header className="header"><Link to="/" className="brand"><span className="brand-mark">✦</span>DRAGON<span>DEMO</span></Link><span className="badge header-demo">ТОЛЬКО ДЕМО</span><div className="header-spacer"/><button className="icon-button" onClick={toggleSound} aria-label={sound ? 'Выключить звук' : 'Включить звук'}>{sound ? '♫' : '♪̸'}</button>{user && token ? <><div className="balance"><span className="coin">✦</span> {user.balance.toLocaleString('ru-RU')} <span className="muted tiny">DEMO</span></div><Link to="/history" className="icon-button profile-link">{user.username}</Link><button className="icon-button" onClick={logout}>Выйти</button></> : <Link to="/auth" className="button-primary">Войти</Link>}</header><div className="workspace"><nav className="sidebar"><div className="section-label">Меню</div><NavLink to="/" end className={({isActive}) => `nav-link ${isActive ? 'active' : ''}`}><span className="nav-icon">▦</span> Все игры</NavLink><NavLink to="/history" className={({isActive}) => `nav-link ${isActive ? 'active' : ''}`}><span className="nav-icon">◷</span> История</NavLink><div className="nav-sep"/><div className="section-label">Игры</div>{games.map(g => <NavLink key={g.id} to={`/game/${g.id}`} className={({isActive}) => `nav-link ${isActive ? 'active' : ''}`}><span className="nav-icon">{g.icon}</span>{g.label}</NavLink>)}</nav><main className="main"><AnimatePresence mode="wait"><Routes><Route path="/" element={<Home/>}/><Route path="/auth" element={<Auth/>}/><Route path="/history" element={<History/>}/><Route path="/game/:game" element={<Game/>}/><Route path="*" element={<Home/>}/></Routes></AnimatePresence></main><Live feed={feed} leaders={leaders}/></div></div>;
}
````

## client/src/games/crash/engine.ts

````
export const CRASH_ANIMATION = { bobSpeed: 3, bobHeight: 0.14, shardCount: 10 } as const;
````

## client/src/games/crash/logic.ts

````
import type { GameStatus } from '../../three/game-scene';

export const showsDebris = (status: GameStatus): boolean => status === 'lost';
````

## client/src/games/crash/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { Physics, RigidBody } from '@react-three/rapier';
import { useRef } from 'react';
import type { Group } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { CRASH_ANIMATION } from './engine';
import { showsDebris } from './logic';

function Rocket({ status }: GameSceneProps) {
  const rocket = useRef<Group>(null);
  useFrame(({ clock }) => {
    if (rocket.current) {
      rocket.current.position.y = 1.6 + (status === 'running' ? Math.sin(clock.elapsedTime * CRASH_ANIMATION.bobSpeed) * CRASH_ANIMATION.bobHeight : 0);
      rocket.current.rotation.z = -0.35;
    }
  });
  return <group ref={rocket} position={[0, 1.6, 0]}>
    <mesh castShadow><cylinderGeometry args={[0.35, 0.48, 1.5, 24]} /><meshStandardMaterial color="#e8f1ff" metalness={0.65} roughness={0.26} /></mesh>
    <mesh castShadow position={[0, 1.05, 0]}><coneGeometry args={[0.35, 0.65, 24]} /><meshStandardMaterial color="#fc4c7a" /></mesh>
    <mesh position={[0, 0.2, 0.37]}><sphereGeometry args={[0.2, 24, 16]} /><meshStandardMaterial color="#51ddff" emissive="#25baff" emissiveIntensity={2} /></mesh>
    <mesh position={[0, -0.95, 0]}><coneGeometry args={[0.23, status === 'running' ? 0.7 : 0.25, 16]} /><meshStandardMaterial color="#ff8e4f" emissive="#ff5217" emissiveIntensity={2} /></mesh>
  </group>;
}

function Debris() {
  return <Physics gravity={[0, -9.81, 0]}><RigidBody type="fixed" colliders="cuboid" position={[0, -0.2, 0]}><mesh visible={false}><boxGeometry args={[20, 0.2, 20]} /></mesh></RigidBody>
    {Array.from({ length: 10 }, (_, i) => <RigidBody key={i} colliders="cuboid" position={[Math.cos(i * 1.8) * 0.35, 2 + (i % 3) * 0.2, Math.sin(i * 1.8) * 0.35]} linearVelocity={[Math.cos(i * 1.8) * 2.2, 1 + (i % 3), Math.sin(i * 1.8) * 2.2]} angularVelocity={[i, 2, i * 0.5]} restitution={0.35}>
      <mesh castShadow rotation={[i, i * 0.6, 0]}><boxGeometry args={[0.25, 0.18, 0.3]} /><meshStandardMaterial color={i % 2 ? '#fc4c7a' : '#e8f1ff'} metalness={0.6} roughness={0.3} /></mesh>
    </RigidBody>)}
  </Physics>;
}

export default function CrashScene(props: GameSceneProps) {
  return <GameStage {...props} label="Crash" decorativePhysics><Floor />{showsDebris(props.status) ? <Debris key="debris" /> : <Rocket status={props.status} />}</GameStage>;
}
````

## client/src/games/crash/ui.tsx

````
export { default } from './scene';
export { default as CrashScene } from './scene';
export type { GameSceneProps as CrashSceneProps } from '../../three/game-scene';
````

## client/src/games/dice/engine.ts

````
export const DICE_ANIMATION = { gravity: -9.81, startingHeight: 3 } as const;
````

## client/src/games/dice/logic.ts

````
import type { GameStatus } from '../../three/game-scene';

export const isRolling = (status: GameStatus): boolean => status === 'running';
````

## client/src/games/dice/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { CuboidCollider, Physics, RigidBody } from '@react-three/rapier';
import { useRef } from 'react';
import type { Mesh } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { DICE_ANIMATION } from './engine';
import { isRolling } from './logic';

function GlowRing() {
  const ring = useRef<Mesh>(null);
  useFrame((_, delta) => { if (ring.current) ring.current.rotation.z += delta * 0.2; });
  return <mesh ref={ring} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}><torusGeometry args={[2.2, 0.035, 8, 64]} /><meshStandardMaterial color="#54bcff" emissive="#278cff" emissiveIntensity={2} /></mesh>;
}

function Die({ x, running }: { x: number; running: boolean }) {
  return <RigidBody position={[x, running ? DICE_ANIMATION.startingHeight : 1, 0]} colliders="cuboid" restitution={0.4} linearVelocity={running ? [x * -0.7, 1, 0.8] : [0, 0, 0]} angularVelocity={running ? [4, 5, 2] : [0, 0, 0]}>
    <mesh castShadow><boxGeometry args={[1, 1, 1]} /><meshStandardMaterial color="#f3f8ff" roughness={0.28} /></mesh>
    {[[-0.25, -0.25], [0, 0], [0.25, 0.25]].map(([xPos, yPos], i) => <mesh key={i} position={[xPos, yPos, 0.505]}><sphereGeometry args={[0.07, 12, 8]} /><meshStandardMaterial color="#273552" /></mesh>)}
  </RigidBody>;
}

export default function DiceScene(props: GameSceneProps) {
  return <GameStage {...props} label="Dice" decorativePhysics><Floor /><GlowRing /><Physics key={props.status} gravity={[0, -9.81, 0]}><RigidBody type="fixed" colliders={false}><CuboidCollider args={[5, 0.1, 5]} position={[0, -0.1, 0]} /></RigidBody><Die x={-0.65} running={isRolling(props.status)} /><Die x={0.65} running={isRolling(props.status)} /></Physics></GameStage>;
}
````

## client/src/games/dice/ui.tsx

````
export { default } from './scene';
export { default as DiceScene } from './scene';
export type { GameSceneProps as DiceSceneProps } from '../../three/game-scene';
````

## client/src/games/mines/engine.ts

````
export const MINES_BOARD = { columns: 5, rows: 5, spacing: 0.9 } as const;
````

## client/src/games/mines/logic.ts

````
export const isTileSelected = (selected: readonly number[], index: number): boolean => selected.includes(index);
````

## client/src/games/mines/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import type { Mesh } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { MINES_BOARD } from './engine';
import { isTileSelected } from './logic';

function Tile({ index, selected, onSelect }: { index: number; selected: boolean; onSelect?: (index: number) => void }) {
  const tile = useRef<Mesh>(null);
  useFrame(({ clock }) => { if (tile.current) tile.current.position.y = selected ? 0.35 + Math.sin(clock.elapsedTime * 2 + index) * 0.025 : 0.2; });
  return <mesh ref={tile} castShadow receiveShadow position={[(index % MINES_BOARD.columns - 2) * MINES_BOARD.spacing, 0.2, (Math.floor(index / 5) - 2) * 0.9]} onClick={(event) => { event.stopPropagation(); onSelect?.(index); }}>
    <boxGeometry args={[0.78, 0.3, 0.78]} /><meshStandardMaterial color={selected ? '#54e6c1' : '#394668'} emissive={selected ? '#17c79f' : '#182a55'} emissiveIntensity={selected ? 0.8 : 0.2} metalness={0.35} roughness={0.35} />
  </mesh>;
}

export default function MinesScene(props: GameSceneProps) {
  const selected = props.selected ?? [];
  const controls = <div aria-label="Выбор плиток Mines" style={{ position: 'absolute', right: 10, bottom: 10, display: 'grid', gridTemplateColumns: 'repeat(5, 26px)', gap: 3 }}>
    {Array.from({ length: 25 }, (_, index) => <button key={index} type="button" aria-label={`Плитка ${index + 1}`} aria-pressed={isTileSelected(selected, index)} onClick={() => props.onSelect?.(index)} style={{ width: 26, height: 26, padding: 0, border: '1px solid #8895b5', borderRadius: 4, color: '#fff', background: isTileSelected(selected, index) ? '#158e79' : '#1b2846', cursor: 'pointer', fontSize: 10 }}>{index + 1}</button>)}
  </div>;
  return <GameStage {...props} label="Mines" controls={controls}><Floor />{Array.from({ length: 25 }, (_, i) => <Tile key={i} index={i} selected={selected.includes(i)} onSelect={props.onSelect} />)}</GameStage>;
}
````

## client/src/games/mines/ui.tsx

````
export { default } from './scene';
export { default as MinesScene } from './scene';
export type { GameSceneProps as MinesSceneProps } from '../../three/game-scene';
````

## client/src/games/roulette/engine.ts

````
export const ROULETTE_ANIMATION = { segments: 24, spinSpeed: 0.8 } as const;
````

## client/src/games/roulette/logic.ts

````
import type { GameStatus } from '../../three/game-scene';

export const isSpinning = (status: GameStatus): boolean => status === 'running';
````

## client/src/games/roulette/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { BallCollider, CuboidCollider, CylinderCollider, Physics, RigidBody } from '@react-three/rapier';
import { useRef } from 'react';
import type { Group } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { ROULETTE_ANIMATION } from './engine';
import { isSpinning } from './logic';

function Wheel({ running }: { running: boolean }) {
  const wheel = useRef<Group>(null);
  useFrame((_, delta) => { if (wheel.current && running) wheel.current.rotation.y += delta * ROULETTE_ANIMATION.spinSpeed; });
  return <group ref={wheel} position={[0, 0.22, 0]}>
    <mesh castShadow receiveShadow><cylinderGeometry args={[2.4, 2.5, 0.3, 48]} /><meshStandardMaterial color="#362e55" metalness={0.7} roughness={0.3} /></mesh>
    {Array.from({ length: 24 }, (_, i) => <mesh key={i} rotation={[0, i * Math.PI / 12, 0]}><cylinderGeometry args={[2.26, 2.26, 0.32, 32, 1, false, 0, Math.PI / 12]} /><meshStandardMaterial color={i === 0 ? '#159f78' : i % 2 ? '#ec4260' : '#19233c'} /></mesh>)}
    <mesh position={[0, 0.22, 0]}><cylinderGeometry args={[0.38, 0.7, 0.35, 32]} /><meshStandardMaterial color="#f0bd53" metalness={0.8} roughness={0.22} /></mesh>
  </group>;
}

function Ball() {
  return <Physics gravity={[0, -9.81, 0]}>
    <RigidBody type="fixed" colliders={false}><CylinderCollider args={[0.08, 2.35]} position={[0, 0.48, 0]} />
      {Array.from({ length: 24 }, (_, i) => { const a = i * Math.PI / 12; return <CuboidCollider key={i} args={[0.32, 0.4, 0.07]} position={[Math.sin(a) * 2.33, 0.8, Math.cos(a) * 2.33]} rotation={[0, a, 0]} />; })}
    </RigidBody>
    <RigidBody position={[1.75, 0.8, 0]} colliders={false} linearVelocity={[0, 0, 3]} restitution={0.5} friction={0.15}><BallCollider args={[0.13]} /><mesh castShadow><sphereGeometry args={[0.13, 20, 12]} /><meshStandardMaterial color="#fff9df" metalness={0.2} roughness={0.3} /></mesh></RigidBody>
  </Physics>;
}

export default function RouletteScene(props: GameSceneProps) {
  return <GameStage {...props} label="Roulette" decorativePhysics><Floor /><Wheel running={isSpinning(props.status)} /><Ball key={props.status} /></GameStage>;
}
````

## client/src/games/roulette/ui.tsx

````
export { default } from './scene';
export { default as RouletteScene } from './scene';
export type { GameSceneProps as RouletteSceneProps } from '../../three/game-scene';
````

## client/src/games/slots/engine.ts

````
export const SLOTS_ANIMATION = { reelCount: 3, spinSpeed: 4 } as const;
````

## client/src/games/slots/logic.ts

````
import type { GameStatus } from '../../three/game-scene';

export const areReelsSpinning = (status: GameStatus): boolean => status === 'running';
````

## client/src/games/slots/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import type { Group } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { SLOTS_ANIMATION } from './engine';
import { areReelsSpinning } from './logic';

const colors = ['#fc5477', '#ffd35f', '#6eddf0', '#a486ff', '#5be6a9', '#ff914f'];
function Reel({ index, running }: { index: number; running: boolean }) {
  const reel = useRef<Group>(null);
  useFrame((_, delta) => { if (reel.current && running) reel.current.rotation.x += delta * (SLOTS_ANIMATION.spinSpeed + index * 0.5); });
  return <group ref={reel} position={[(index - 1) * 1.05, 1.65, 0]}>
    <mesh rotation={[0, 0, Math.PI / 2]} castShadow><cylinderGeometry args={[0.72, 0.72, 0.84, 32]} /><meshStandardMaterial color="#e5e9f7" metalness={0.4} roughness={0.3} /></mesh>
    {colors.map((color, i) => { const a = i * Math.PI / 3; return <mesh key={color} position={[0, Math.sin(a) * 0.725, Math.cos(a) * 0.725]} rotation={[-a, 0, 0]}><boxGeometry args={[0.53, 0.38, 0.04]} /><meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.35} /></mesh>; })}
  </group>;
}
export default function SlotsScene(props: GameSceneProps) {
  return <GameStage {...props} label="Slots"><Floor /><mesh position={[0, 1.55, -0.55]} castShadow><boxGeometry args={[3.65, 2.35, 0.5]} /><meshStandardMaterial color="#2a3153" metalness={0.65} roughness={0.3} /></mesh>{[0, 1, 2].map(i => <Reel key={i} index={i} running={areReelsSpinning(props.status)} />)}<mesh position={[0, 0.35, 0]}><boxGeometry args={[3.8, 0.3, 1.65]} /><meshStandardMaterial color="#bb6cff" emissive="#662fc0" emissiveIntensity={1.2} /></mesh></GameStage>;
}
````

## client/src/games/slots/ui.tsx

````
export { default } from './scene';
export { default as SlotsScene } from './scene';
export type { GameSceneProps as SlotsSceneProps } from '../../three/game-scene';
````

## client/src/games/wheel/engine.ts

````
export const WHEEL_ANIMATION = { segments: 8, spinSpeed: 1.8 } as const;
````

## client/src/games/wheel/logic.ts

````
import type { GameStatus } from '../../three/game-scene';

export const isWheelSpinning = (status: GameStatus): boolean => status === 'running';
````

## client/src/games/wheel/scene.tsx

````
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import type { Group } from 'three';
import { Floor, GameStage, type GameSceneProps } from '../../three/game-scene';
import { WHEEL_ANIMATION } from './engine';
import { isWheelSpinning } from './logic';

const colors = ['#fb537a', '#f2b34f', '#52d8b8', '#6789ef', '#ac78f4', '#f48958', '#54c9ee', '#e45eaf'];
function SpinningWheel({ running }: { running: boolean }) {
  const wheel = useRef<Group>(null);
  useFrame((_, delta) => { if (wheel.current && running) wheel.current.rotation.z -= delta * WHEEL_ANIMATION.spinSpeed; });
  return <group ref={wheel} position={[0, 2, 0]}>
    {colors.map((color, i) => <mesh key={color} rotation={[0, 0, i * Math.PI / 4]} castShadow><circleGeometry args={[1.7, 12, 0, Math.PI / 4]} /><meshStandardMaterial color={color} side={2} roughness={0.4} /></mesh>)}
    <mesh position={[0, 0, 0.06]}><ringGeometry args={[1.64, 1.76, 64]} /><meshStandardMaterial color="#ffdc80" metalness={0.8} roughness={0.22} /></mesh>
    <mesh position={[0, 0, 0.1]}><circleGeometry args={[0.22, 32]} /><meshStandardMaterial color="#fff2cc" emissive="#ffbc44" emissiveIntensity={0.8} /></mesh>
  </group>;
}
export default function WheelScene(props: GameSceneProps) {
  return <GameStage {...props} label="Wheel"><Floor /><mesh position={[0, 1.05, -0.2]} castShadow><boxGeometry args={[0.3, 2, 0.35]} /><meshStandardMaterial color="#4c587b" metalness={0.7} roughness={0.3} /></mesh><SpinningWheel running={isWheelSpinning(props.status)} /><mesh position={[0, 3.8, 0.13]} rotation={[0, 0, Math.PI]}><coneGeometry args={[0.18, 0.4, 3]} /><meshStandardMaterial color="#ffe17b" emissive="#fc9c26" emissiveIntensity={1} /></mesh></GameStage>;
}
````

## client/src/games/wheel/ui.tsx

````
export { default } from './scene';
export { default as WheelScene } from './scene';
export type { GameSceneProps as WheelSceneProps } from '../../three/game-scene';
````

## client/src/hooks/useWebGL.ts

````
import { useMemo } from 'react';
export function useWebGL(): boolean {
  return useMemo(() => {
    try { const canvas = document.createElement('canvas'); return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl')); }
    catch { return false; }
  }, []);
}
````

## client/src/lib/api.ts

````
import { useStore } from '../store/useStore';

export async function request<T>(path: string, body?: object): Promise<T> {
  const token = useStore.getState().token;
  const response = await fetch(`/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  });
  const data: unknown = await response.json();
  if (!response.ok) {
    const message = typeof data === 'object' && data !== null && 'error' in data && typeof data.error === 'string' ? data.error : 'Ошибка сервера';
    throw new Error(message);
  }
  return data as T;
}
````

## client/src/lib/games.ts

````
export const games = [
  { id: 'crash', label: 'Ракета', subtitle: 'Успей забрать', icon: '✦', color: '#a67aff', tag: 'POPULAR' },
  { id: 'mines', label: 'Мины', subtitle: 'Найди кристаллы', icon: '◆', color: '#55dce5', tag: 'STRATEGY' },
  { id: 'dice', label: 'Кости', subtitle: 'Проверь удачу', icon: '⚄', color: '#a47aff', tag: 'CLASSIC' },
  { id: 'roulette', label: 'Рулетка', subtitle: 'Сделай свой выбор', icon: '◉', color: '#ff8b77', tag: 'CLASSIC' },
  { id: 'slots', label: 'Слоты', subtitle: 'Три барабана', icon: '✧', color: '#edb953', tag: 'ARCADE' },
  { id: 'wheel', label: 'Колесо', subtitle: 'Поймай множитель', icon: '◈', color: '#6ce9c6', tag: 'ARCADE' }
] as const;
export type GameId = typeof games[number]['id'];
export const isGame = (s: string): s is GameId => games.some(g => g.id === s);
````

## client/src/lib/socket.ts

````
import { io, type Socket } from 'socket.io-client';
let connection: Socket | null = null;
export function connectSocket(token: string): Socket {
  connection?.disconnect();
  connection = io({ auth: { token } });
  return connection;
}
export function getSocket(): Socket | null { return connection; }
export function disconnectSocket(): void { connection?.disconnect(); connection = null; }
````

## client/src/lib/sound.ts

````
import { Howl } from 'howler';
import { useStore } from '../store/useStore';

function tone(frequency: number, duration: number): Howl {
  const rate = 22050, samples = Math.floor(rate * duration);
  const buffer = new ArrayBuffer(44 + samples * 2), view = new DataView(buffer);
  const text = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  text(0, 'RIFF'); view.setUint32(4, 36 + samples * 2, true); text(8, 'WAVE'); text(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true); text(36, 'data'); view.setUint32(40, samples * 2, true);
  for (let i = 0; i < samples; i++) view.setInt16(44 + i * 2, Math.sin(2 * Math.PI * frequency * i / rate) * (1 - i / samples) * 8000, true);
  const blob = new Blob([buffer], { type: 'audio/wav' });
  return new Howl({ src: [URL.createObjectURL(blob)], format: ['wav'], volume: 0.3 });
}
const sounds: Partial<Record<'bet' | 'win' | 'lose' | 'spin', Howl>> = {};
export function playSound(kind: 'bet' | 'win' | 'lose' | 'spin') {
  if (!useStore.getState().sound) return;
  sounds[kind] ??= tone({ bet: 440, win: 760, lose: 120, spin: 300 }[kind], kind === 'lose' ? 0.45 : 0.18);
  sounds[kind]?.play();
}
````

## client/src/lib/types.ts

````
import type { GameId } from './games';
import type { User } from '../store/useStore';
export interface Round {
  id: string; game: GameId; status: 'active' | 'won' | 'lost'; bet: number; payout: number;
  createdAt: number; finishedAt: number | null; serverSeedHash: string; nonce: number;
  clientSeed: string; result: Record<string, unknown>; serverSeed?: string;
}
export interface Commitment { serverSeedHash: string; nonce: number; clientSeed: string }
export interface GameResponse { round: Round; user: User; commitment?: Commitment }
export interface FeedItem { username: string; game: GameId; bet: number; payout: number; status: string }
export interface Leader { username: string; totalPayout: number; wins: number }
````

## client/src/main.tsx

````
import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import './styles/index.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><BrowserRouter><App /></BrowserRouter></React.StrictMode>
);
````

## client/src/pages/Auth.tsx

````
import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { request } from '../lib/api';
import { useStore, type User } from '../store/useStore';

export default function Auth() {
  const [register, setRegister] = useState(false), [username, setUsername] = useState(''), [password, setPassword] = useState('');
  const [error, setError] = useState(''), [pending, setPending] = useState(false);
  const setSession = useStore(s => s.setSession), navigate = useNavigate();
  async function submit(e: FormEvent) {
    e.preventDefault(); setPending(true); setError('');
    try {
      const data = await request<{ token: string; user: User }>(`/auth/${register ? 'register' : 'login'}`, { username, password });
      setSession(data.token, data.user); navigate('/');
    } catch (err) { setError(err instanceof Error ? err.message : 'Ошибка входа'); }
    finally { setPending(false); }
  }
  return <div className="auth"><div className="panel"><div className="eyebrow">Только демо · Без реальных денег</div><h1>{register ? 'Создать профиль' : 'С возвращением'}</h1><p className="muted small">Виртуальные кредиты нельзя купить или вывести.</p><form onSubmit={submit}><div><label className="field-label" htmlFor="username">Имя игрока</label><input id="username" className="input" value={username} onChange={e => setUsername(e.target.value)} autoComplete="username" required /></div><div><label className="field-label" htmlFor="password">Пароль</label><input id="password" className="input" type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete={register ? 'new-password' : 'current-password'} required /></div>{error && <div className="error" role="alert">{error}</div>}<button disabled={pending} className="button-primary">{pending ? 'Загрузка…' : register ? 'Зарегистрироваться' : 'Войти'}</button><button type="button" className="button-secondary" onClick={() => { setRegister(!register); setError(''); }}>{register ? 'Уже есть профиль? Войти' : 'Создать профиль'}</button></form></div></div>;
}
````

## client/src/pages/Game.tsx

````
import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useState, type ErrorInfo, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { io } from 'socket.io-client';
import { motion } from 'framer-motion';
import { request } from '../lib/api';
import { games, isGame, type GameId } from '../lib/games';
import { playSound } from '../lib/sound';
import type { Commitment, GameResponse, Round } from '../lib/types';
import { useStore } from '../store/useStore';
import { useWebGL } from '../hooks/useWebGL';

const scenes = {
  crash: lazy(() => import('../games/crash/scene')), mines: lazy(() => import('../games/mines/scene')),
  dice: lazy(() => import('../games/dice/scene')), roulette: lazy(() => import('../games/roulette/scene')),
  slots: lazy(() => import('../games/slots/scene')), wheel: lazy(() => import('../games/wheel/scene'))
};
class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(_error: Error, _info: ErrorInfo) { /* The 2D view remains usable when a renderer fails. */ }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}
function num(value: unknown, fallback = 0): number { return typeof value === 'number' && Number.isFinite(value) ? value : fallback; }
function numbers(value: unknown): number[] { return Array.isArray(value) ? value.filter((x): x is number => typeof x === 'number') : []; }
function Fallback({ game, selected, onSelect, active }: { game: GameId; selected: number[]; onSelect: (index: number) => void; active: boolean }) {
  return <div className="fallback"><div>{game === 'mines' ? <div className="mines-fallback">{Array.from({length:25}, (_, i) => <button aria-label={`Плитка ${i + 1}`} className="mine-tile" key={i} onClick={() => onSelect(i)} disabled={!active || selected.includes(i)}>{selected.includes(i) ? '◆' : '·'}</button>)}</div> : <div className="fallback-icon">{games.find(g => g.id === game)?.icon}</div>}<p className="muted small">2D-режим</p></div></div>;
}
async function sha256(text: string): Promise<string> {
  if (!/^[0-9a-f]{64}$/i.test(text)) throw new Error('Invalid server seed');
  const seedBytes = Uint8Array.from(text.match(/.{2}/g) ?? [], pair => Number.parseInt(pair, 16));
  const bytes = await crypto.subtle.digest('SHA-256', seedBytes);
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, '0')).join('');
}
export default function Game() {
  const { game: param = '' } = useParams();
  const game: GameId = isGame(param) ? param : 'crash';
  const meta = games.find(g => g.id === game)!;
  const token = useStore(s => s.token), setUser = useStore(s => s.setUser);
  const fallbackSetting = useStore(s => s.fallback), toggleFallback = useStore(s => s.toggleFallback);
  const webgl = useWebGL();
  const [bet, setBet] = useState(100), [mineCount, setMineCount] = useState(3), [target, setTarget] = useState(50);
  const [direction, setDirection] = useState('under'), [choice, setChoice] = useState('red'), [numberChoice, setNumberChoice] = useState(0);
  const [auto, setAuto] = useState(2), [autoEnabled, setAutoEnabled] = useState(false);
  const [round, setRound] = useState<Round | null>(null), [commitment, setCommitment] = useState<Commitment | null>(null);
  const [seedInput, setSeedInput] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now()), [verified, setVerified] = useState<string>('');
  const [animationUntil, setAnimationUntil] = useState(0);
  const refresh = useCallback(async () => {
    const [fair, active, history, me] = await Promise.all([
      request<{ commitment: Commitment }>('/fairness'), request<{ round: Round | null }>('/active'),
      request<{ rounds: Round[] }>('/history'), request<{ user: import('../store/useStore').User }>('/me')
    ]);
    setCommitment(fair.commitment); setSeedInput(fair.commitment.clientSeed); setRound(active.round ?? history.rounds[0] ?? null); setUser(me.user);
  }, [setUser]);
  useEffect(() => { if (!token) { setRound(null); setCommitment(null); return; } void refresh().catch(e => setError(e instanceof Error ? e.message : 'Ошибка загрузки')); }, [token, game, refresh]);
  useEffect(() => {
    if (!token) return;
    const socket = io({ auth: { token } });
    socket.on('round:update', (update: Round) => {
      setRound(update);
      if (update.status !== 'active') { void request<{ commitment: Commitment }>('/fairness').then(d => setCommitment(d.commitment)).catch(() => {}); }
    });
    return () => { socket.disconnect(); };
  }, [token]);
  useEffect(() => { const timer = window.setInterval(() => setNow(Date.now()), 100); return () => window.clearInterval(timer); }, []);
  useEffect(() => {
    setVerified('');
    if (round?.serverSeed) void sha256(round.serverSeed).then(hash => setVerified(hash === round.serverSeedHash ? 'Хеш подтверждён' : 'Хеш не совпадает')).catch(() => setVerified('Проверка хеша недоступна в этом браузере'));
  }, [round?.serverSeed, round?.serverSeedHash]);
  const active = round?.status === 'active', activeHere = Boolean(active && round?.game === game);
  const selected = useMemo(() => numbers(round?.game === 'mines' ? round.result.revealed : []), [round]);
  const currentMultiplier = activeHere && game === 'crash' ? Math.min(100, Math.floor(Math.exp(0.12 * Math.max(0, now - num(round?.result.startedAt, now)) / 1000) * 100) / 100) : num(round?.result.multiplier, 1);
  const doAction = useCallback(async (action: string, extra: Record<string, unknown> = {}) => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const data = await request<GameResponse>(`/games/${game}/${action}`, extra);
      setRound(data.round); setUser(data.user); if (data.commitment) setCommitment(data.commitment);
      if (data.round.status === 'won') playSound('win'); else if (data.round.status === 'lost') playSound('lose'); else playSound('bet');
    } catch (e) { setError(e instanceof Error ? e.message : 'Ошибка игры'); void refresh().catch(() => {}); }
    finally { setBusy(false); }
  }, [busy, game, refresh, setUser]);
  useEffect(() => { if (game === 'crash' && activeHere && autoEnabled && auto >= 1.01 && currentMultiplier >= auto && !busy) void doAction('cashout'); }, [game, activeHere, autoEnabled, auto, currentMultiplier, busy, doAction]);
  function start() {
    if (!commitment) { setError('Дождитесь хеша следующего раунда.'); return; }
    const base = { bet, serverSeedHash: commitment.serverSeedHash };
    if (game !== 'mines' && game !== 'crash') { setAnimationUntil(Date.now() + 1800); playSound('spin'); }
    if (game === 'mines') void doAction('start', { ...base, mines: mineCount });
    else if (game === 'crash') void doAction('start', base);
    else if (game === 'dice') void doAction('play', { ...base, target, direction });
    else if (game === 'roulette') void doAction('play', { ...base, choice: choice === 'number' ? numberChoice : choice });
    else void doAction('play', base);
  }
  async function changeSeed() {
    setBusy(true); setError('');
    try { const data = await request<{ commitment: Commitment }>('/fairness/client-seed', { clientSeed: seedInput }); setCommitment(data.commitment); }
    catch (e) { setError(e instanceof Error ? e.message : 'Ошибка seed'); }
    finally { setBusy(false); }
  }
  const onSelect = (index: number) => { if (game === 'mines' && activeHere && !selected.includes(index)) void doAction('reveal', { index }); };
  const displayRound = round?.game === game ? round : null;
  const sceneResult = game === 'dice' ? num(displayRound?.result.value) : game === 'roulette' ? num(displayRound?.result.number) : game === 'wheel' ? num(displayRound?.result.segment) : num(displayRound?.result.multiplier);
  const Scene = scenes[game];
  const fallback = <Fallback game={game} selected={selected} onSelect={onSelect} active={activeHere}/>;
  if (!token) return <div className="panel"><p>Чтобы играть на виртуальные кредиты, войдите в демо-профиль.</p><Link to="/auth" className="button-primary">Войти</Link></div>;
  return <motion.div key={game} initial={{opacity:0,y:8}} animate={{opacity:1,y:0}}><div className="game-top"><div><div className="eyebrow">Демо-игра</div><h1>{meta.label}</h1><div className="muted small">{meta.subtitle}</div></div><button className="button-secondary" onClick={toggleFallback}>{fallbackSetting ? 'Включить 3D' : 'Переключить в 2D'}</button></div><div className="game-layout"><div className="panel controls"><div><label htmlFor="bet">Ставка · DEMO</label><input id="bet" className="input" type="number" step="1" min="1" value={bet} disabled={Boolean(active)} onChange={e => setBet(Number(e.target.value))}/></div><div className="control-buttons"><button className="button-secondary" disabled={Boolean(active)} onClick={() => setBet(Math.max(1, Math.floor(bet / 2)))}>½</button><button className="button-secondary" disabled={Boolean(active)} onClick={() => setBet(bet * 2)}>2×</button></div>{game === 'mines' && <div><label htmlFor="mineCount">Количество мин</label><input id="mineCount" className="input" type="number" min="1" max="24" disabled={Boolean(active)} value={mineCount} onChange={e => setMineCount(Number(e.target.value))}/></div>}{game === 'dice' && <><div><label htmlFor="target">Порог: {target}</label><input id="target" type="range" min="2" max="98" value={target} disabled={Boolean(active)} onChange={e => setTarget(Number(e.target.value))} style={{width:'100%'}}/></div><select aria-label="Направление" className="input" value={direction} onChange={e => setDirection(e.target.value)}><option value="under">Меньше порога</option><option value="over">Больше порога</option></select></>}{game === 'roulette' && <><div><label htmlFor="choice">Выбор</label><select id="choice" className="input" value={choice} onChange={e => setChoice(e.target.value)}><option value="red">Красное</option><option value="black">Чёрное</option><option value="green">Зелёное</option><option value="even">Чётное</option><option value="odd">Нечётное</option><option value="number">Число</option></select></div>{choice === 'number' && <input aria-label="Число рулетки" className="input" type="number" min="0" max="36" value={numberChoice} onChange={e => setNumberChoice(Number(e.target.value))}/>}</>}{game === 'crash' && <><label><input type="checkbox" checked={autoEnabled} onChange={e => setAutoEnabled(e.target.checked)}/> Автозабор</label>{autoEnabled && <input className="input" aria-label="Множитель автозабора" type="number" min="1.01" step="0.01" value={auto} onChange={e => setAuto(Number(e.target.value))}/>}</>}{active && !activeHere && <div className="notice">Есть незавершённый раунд в другой игре. <Link to={`/game/${round?.game}`}>Вернуться к нему →</Link></div>}{activeHere ? <>{game === 'mines' && <div className="notice">Откройте плитку на поле или заберите выигрыш.</div>}<button disabled={busy || (game === 'mines' && selected.length === 0)} className="button-primary button-danger" onClick={() => void doAction('cashout')}>Забрать · {currentMultiplier.toFixed(2)}×</button></> : <button disabled={busy || now < animationUntil || Boolean(active) || !commitment || !Number.isInteger(bet) || bet < 1} className="button-primary" onClick={start}>{busy ? 'Подождите…' : 'Сделать ставку'}</button>}{error && <div className="error" role="alert">{error}</div>}<div className="notice">Только виртуальные кредиты. Анимация иллюстрирует серверный результат. Автозабор зависит от задержки сети.</div></div><div className="scene-wrap"><SceneBoundary key={game} fallback={fallback}><Suspense fallback={<div className="fallback muted">Загружаем сцену…</div>}>{!webgl || fallbackSetting ? fallback : <Scene status={now < animationUntil ? 'running' : !displayRound ? 'idle' : displayRound.status === 'active' ? 'running' : displayRound.status} result={sceneResult} selected={selected} onSelect={onSelect}/>}</Suspense></SceneBoundary><div className="scene-overlay"><span className="eyebrow">{activeHere ? 'Раунд идёт' : displayRound ? 'Раунд завершён' : 'Готово к игре'}</span>{game === 'crash' && activeHere && <strong>{currentMultiplier.toFixed(2)}×</strong>}</div>{displayRound && displayRound.status !== 'active' && now >= animationUntil && <div className="modal-result"><strong className={displayRound.payout > 0 ? 'success' : ''}>{displayRound.payout > 0 ? `Выплата ${displayRound.payout} DEMO` : 'Без выплаты'}</strong><div className="muted" style={{marginTop:5}}>{Object.entries(displayRound.result).filter(([key]) => key !== 'minePositions').map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : String(value)}`).join(' · ')}</div></div>}</div></div><section className="panel details"><div className="section-head" style={{margin:'0 0 16px'}}><div><div className="eyebrow">Прозрачность</div><h2>Provably fair</h2></div></div><div className="detail-grid"><div><div className="field-label">Хеш до следующей ставки</div><div className="hash">{commitment?.serverSeedHash ?? 'Загрузка…'}</div><div className="muted tiny">Nonce: {commitment?.nonce ?? '—'}</div></div><div><div className="field-label">Client seed</div><div style={{display:'flex',gap:8}}><input className="input" aria-label="Client seed" value={seedInput} disabled={Boolean(active)} onChange={e => setSeedInput(e.target.value)}/><button className="button-secondary" disabled={busy || Boolean(active)} onClick={() => void changeSeed()}>Сохранить</button></div></div></div>{displayRound && <div style={{marginTop:18}}><div className="field-label">Данные {displayRound.status === 'active' ? 'текущего' : 'завершённого'} раунда</div><div className="hash">hash: {displayRound.serverSeedHash}<br/>client seed: {displayRound.clientSeed}<br/>nonce: {displayRound.nonce}<br/>{displayRound.serverSeed && <>server seed: {displayRound.serverSeed}<br/><span className={verified === 'Хеш подтверждён' ? 'success' : 'error'}>{verified}</span></>}</div></div>}<p className="muted tiny">Проверка выше подтверждает только соответствие раскрытого server seed предварительному SHA-256 хешу. Алгоритм результата описан в README.</p></section></motion.div>;
}
````

## client/src/pages/History.tsx

````
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { request } from '../lib/api';
import { games } from '../lib/games';
import type { Round } from '../lib/types';
import { useStore } from '../store/useStore';

export default function History() {
  const token = useStore(s => s.token), user = useStore(s => s.user);
  const [rounds, setRounds] = useState<Round[]>([]), [error, setError] = useState('');
  useEffect(() => { if (token) void request<{ rounds: Round[] }>('/history').then(d => setRounds(d.rounds)).catch(e => setError(e instanceof Error ? e.message : 'Ошибка')); }, [token]);
  if (!token) return <div className="panel"><p>Для просмотра истории войдите в профиль.</p><Link to="/auth" className="button-primary">Войти</Link></div>;
  const profit = rounds.reduce((total, r) => total + r.payout - r.bet, 0);
  return <><div className="section-head" style={{marginTop:0}}><div><div className="eyebrow">Ваш профиль</div><h2>{user?.username}</h2><div className="muted small">История завершённых раундов</div></div></div><div className="detail-grid"><div className="panel"><div className="muted small">Раунды в истории</div><h2>{rounds.length}</h2></div><div className="panel"><div className="muted small">Результат по истории</div><h2 className={profit >= 0 ? 'success' : 'error'}>{profit > 0 ? '+' : ''}{profit} DEMO</h2></div></div><div className="panel details"><h2>Последние раунды</h2>{error && <div className="error">{error}</div>}{rounds.length === 0 ? <p className="empty">Завершённые раунды появятся здесь.</p> : <div className="scroll"><table className="history-table"><thead><tr><th>Игра</th><th>Время</th><th>Ставка</th><th>Выплата</th><th>Хеш seed</th></tr></thead><tbody>{rounds.map(r => <tr key={r.id}><td>{games.find(g => g.id === r.game)?.label ?? r.game}</td><td>{new Date(r.createdAt).toLocaleString('ru-RU')}</td><td>{r.bet}</td><td>{r.payout}</td><td title={r.serverSeedHash} className="hash">{r.serverSeedHash.slice(0, 12)}…</td></tr>)}</tbody></table></div>}</div></>;
}
````

## client/src/pages/Home.tsx

````
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { games } from '../lib/games';
import type { CSSProperties } from 'react';
export default function Home() {
  return <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}><div className="hero"><div className="eyebrow">Добро пожаловать в Dragon Demo</div><h1>Играй ярко.<br />Рискуй виртуально.</h1><p>Шесть игр в трёх измерениях, проверяемые раунды и только демо-кредиты.</p><Link className="button-primary" to="/game/crash">Запустить ракету ↗</Link></div><div className="section-head"><div><div className="eyebrow">Выбирай игру</div><h2>Игровая коллекция</h2><div className="muted small">Исследуй мир Dragon Demo</div></div><span className="muted tiny">6 ИГР</span></div><div className="cards">{games.map(game => <Link className="game-card" key={game.id} to={`/game/${game.id}`} style={{ '--accent': game.color } as CSSProperties}><div className="card-art"><div className="card-tag">{game.tag}</div><span>{game.icon}</span></div><div className="card-body"><div className="card-title">{game.label} <span style={{float:'right',color:game.color}}>↗</span></div><div className="muted small">{game.subtitle}</div></div></Link>)}</div></motion.div>;
}
````

## client/src/store/useStore.ts

````
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface User { id: number; username: string; balance: number }
interface Store {
  token: string | null;
  user: User | null;
  sound: boolean;
  fallback: boolean;
  setSession: (token: string, user: User) => void;
  setUser: (user: User) => void;
  logout: () => void;
  toggleSound: () => void;
  toggleFallback: () => void;
}
export const useStore = create<Store>()(persist((set) => ({
  token: null, user: null, sound: true, fallback: false,
  setSession: (token, user) => set({ token, user }),
  setUser: user => set({ user }),
  logout: () => set({ token: null, user: null }),
  toggleSound: () => set(state => ({ sound: !state.sound })),
  toggleFallback: () => set(state => ({ fallback: !state.fallback }))
}), { name: 'dragon-demo-session' }));
````

## client/src/styles/index.css

````
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');
@tailwind base;
@tailwind components;
@tailwind utilities;
:root{font-family:'DM Sans',sans-serif;color:#f2f2fa;background:#090b14;font-synthesis:none;text-rendering:optimizeLegibility}*{box-sizing:border-box}body{margin:0;min-width:320px}button,input,select{font:inherit}button,a{transition:.18s ease}button{cursor:pointer}button:disabled{opacity:.45;cursor:not-allowed}a{color:inherit;text-decoration:none}.app{min-height:100vh;background:radial-gradient(ellipse at 48% -20%,#282052 0,transparent 40%),#090b14}.header{height:76px;display:flex;align-items:center;gap:24px;padding:0 32px;border-bottom:1px solid #ffffff0d;background:#0c0d18d9;position:sticky;top:0;z-index:10;backdrop-filter:blur(18px)}.brand{font:700 20px 'Space Grotesk',sans-serif;letter-spacing:.03em;white-space:nowrap}.brand span{color:#ad8bff}.brand-mark{display:inline-grid;place-items:center;color:#fff;background:linear-gradient(135deg,#a979ff,#6e56eb);width:34px;height:34px;border-radius:11px;margin-right:9px;box-shadow:0 0 24px #a979ff55}.header-spacer{flex:1}.badge{font-size:10px;letter-spacing:.13em;color:#87e6ca;font-weight:700;background:#70e9c315;padding:6px 9px;border:1px solid #70e9c329;border-radius:6px;white-space:nowrap}.balance{display:flex;align-items:center;gap:9px;background:#171827;border:1px solid #ffffff0d;border-radius:10px;padding:10px 14px;font-weight:700}.coin{color:#eabd69}.icon-button,.button-secondary{background:#1b1c2b;border:1px solid #ffffff13;color:#dddbea;border-radius:10px;padding:10px 14px}.icon-button:hover,.button-secondary:hover{background:#29283b}.button-primary{background:linear-gradient(110deg,#a37bff,#7754ef);border:0;border-radius:10px;color:white;padding:13px 18px;font-weight:700;box-shadow:0 6px 24px #8059f535}.button-primary:hover:not(:disabled){filter:brightness(1.12);transform:translateY(-1px)}.button-danger{background:linear-gradient(110deg,#d48f4d,#cc5b6a)}.workspace{display:grid;grid-template-columns:210px minmax(0,1fr) 260px;max-width:1920px;margin:auto;min-height:calc(100vh - 76px)}.sidebar{padding:30px 16px;border-right:1px solid #ffffff0a}.section-label{color:#77758d;text-transform:uppercase;font-size:10px;font-weight:700;letter-spacing:.14em;margin:8px 12px 14px}.nav-link{display:flex;gap:12px;align-items:center;color:#9998ad;padding:12px;border-radius:9px;font-size:14px;font-weight:600}.nav-link:hover,.nav-link.active{background:#a57aff18;color:#d9caff}.nav-icon{font-size:18px;width:21px;text-align:center}.nav-sep{height:1px;background:#ffffff0d;margin:22px 10px}.main{min-width:0;padding:32px 36px 72px}.live{padding:30px 18px;border-left:1px solid #ffffff0a;background:#0d0e19}.live-title{display:flex;justify-content:space-between;align-items:center;font:700 15px 'Space Grotesk'}.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#70e9c3;box-shadow:0 0 10px #70e9c3;margin-right:7px}.muted{color:#8d8aa3}.tiny{font-size:11px}.small{font-size:13px}.empty{color:#77758d;font-size:13px;line-height:1.6;padding:20px 0}.feed-item{padding:15px 0;border-bottom:1px solid #ffffff0b;font-size:12px}.feed-row{display:flex;justify-content:space-between;gap:8px}.feed-win{color:#76e4c3;font-weight:700}.hero{border:1px solid #ffffff12;background:radial-gradient(ellipse at 83% 40%,#7850c456,transparent 38%),linear-gradient(125deg,#17152b,#121322 65%,#24203c);border-radius:20px;padding:40px;position:relative;overflow:hidden;min-height:210px}.hero:after{content:'✦';position:absolute;right:12%;top:0;color:#c09aff;font-size:170px;opacity:.22;filter:drop-shadow(0 0 25px #ad7bff)}.eyebrow{color:#b8a0ff;text-transform:uppercase;letter-spacing:.16em;font-size:10px;font-weight:700}.hero h1{font:700 clamp(28px,3vw,42px)/1.1 'Space Grotesk';margin:14px 0}.hero p{color:#aba9c1;font-size:14px;max-width:430px;line-height:1.6}.hero .button-primary{display:inline-block;margin-top:10px}.section-head{display:flex;align-items:end;justify-content:space-between;margin:38px 0 18px}.section-head h2{font:700 20px 'Space Grotesk';margin:0 0 6px}.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.game-card{border:1px solid #ffffff10;background:linear-gradient(150deg,#191a2a,#11121e);border-radius:16px;overflow:hidden;min-width:0}.game-card:hover{transform:translateY(-4px);border-color:#b495ff66}.card-art{height:145px;display:grid;place-items:center;position:relative;background:radial-gradient(ellipse at center,color-mix(in srgb,var(--accent),transparent 78%),transparent 70%)}.card-art span{color:var(--accent);font-size:72px;text-shadow:0 0 35px var(--accent);transform:rotate(-12deg)}.card-body{padding:16px 18px 18px;border-top:1px solid #ffffff0b}.card-title{font:700 16px 'Space Grotesk';margin-bottom:5px}.card-tag{position:absolute;top:13px;left:14px;font-size:9px;color:#c4b6e8;background:#1e1b33b8;border:1px solid #ffffff14;border-radius:5px;padding:5px 7px;letter-spacing:.08em}.game-top{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:20px}.game-top h1{font:700 25px 'Space Grotesk';margin:5px 0}.game-layout{display:grid;grid-template-columns:280px minmax(0,1fr);gap:16px}.panel{background:#141521;border:1px solid #ffffff0d;border-radius:16px;padding:20px}.controls{display:flex;flex-direction:column;gap:15px}.controls label,.field-label{display:block;font-size:12px;color:#a5a3b8;font-weight:600;margin-bottom:7px}.input{width:100%;background:#0d0e19;border:1px solid #ffffff12;color:#f5f4fc;padding:12px;border-radius:9px;outline:none}.input:focus{border-color:#9d77f7}.control-buttons{display:grid;grid-template-columns:1fr 1fr;gap:8px}.scene-wrap{height:420px;position:relative;overflow:hidden;border-radius:16px;background:radial-gradient(ellipse at 50% 45%,#282243,#10111e 70%);border:1px solid #ffffff10}.scene-wrap canvas{display:block}.scene-overlay{position:absolute;top:20px;left:20px;pointer-events:none}.scene-overlay strong{display:block;font:700 24px 'Space Grotesk';margin-top:4px}.fallback{height:100%;display:grid;place-items:center;text-align:center}.fallback-icon{font-size:80px;color:#b69aff;text-shadow:0 0 40px #a481ff}.mines-fallback{display:grid;grid-template-columns:repeat(5,42px);gap:6px}.mine-tile{height:42px;background:#43386e;color:white;border:1px solid #927fc4;border-radius:7px}.details{margin-top:16px}.detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.hash{word-break:break-all;font:11px/1.5 monospace;color:#bdb7d0}.notice{border:1px solid #af87ff26;background:#a780ff0c;border-radius:10px;padding:12px;color:#b8b4ca;font-size:12px;line-height:1.5}.error{color:#ff9caa;font-size:13px}.success{color:#85e5c6}.auth{min-height:70vh;display:grid;place-items:center}.auth .panel{width:min(420px,100%);padding:32px}.auth h1{font:700 28px 'Space Grotesk';margin:0 0 8px}.auth form{display:grid;gap:15px;margin-top:25px}.history-table{width:100%;border-collapse:collapse;font-size:13px}.history-table th{text-align:left;color:#858399;font-size:11px;text-transform:uppercase;letter-spacing:.08em}.history-table td,.history-table th{padding:14px 8px;border-bottom:1px solid #ffffff0d}.scroll{overflow:auto}.modal-result{position:absolute;bottom:18px;right:18px;background:#111421dd;border:1px solid #ffffff22;border-radius:10px;padding:10px 14px;max-width:75%;font-size:12px;backdrop-filter:blur(10px)}
@media(max-width:1250px){.workspace{grid-template-columns:185px minmax(0,1fr)}.live{display:none}.main{padding:28px}.cards{grid-template-columns:repeat(3,minmax(0,1fr))}}@media(max-width:800px){.header{padding:0 16px;gap:10px;height:64px}.brand{font-size:16px}.workspace{display:block}.sidebar{display:flex;overflow-x:auto;gap:5px;padding:10px 12px;border-bottom:1px solid #ffffff0d}.sidebar .section-label,.sidebar .nav-sep{display:none}.nav-link{white-space:nowrap;padding:9px 11px}.nav-icon{font-size:15px}.main{padding:22px 16px 50px}.cards{grid-template-columns:repeat(2,minmax(0,1fr))}.game-layout{grid-template-columns:1fr}.scene-wrap{height:350px;grid-row:1}.controls{grid-row:2}.hero{padding:26px;min-height:190px}.hero:after{right:5%;font-size:120px}.badge.header-demo{display:none}}@media(max-width:420px){.header .profile-link{display:none}.balance{font-size:12px;padding:9px}.brand-mark{width:30px;height:30px}.cards{gap:10px}.card-art{height:105px}.card-art span{font-size:54px}.card-body{padding:12px}.hero:after{opacity:.12}.detail-grid{grid-template-columns:1fr}.scene-wrap{height:300px}.mines-fallback{grid-template-columns:repeat(5,36px)}.mine-tile{height:36px}}
````

## client/src/three/game-scene.tsx

````
import { Canvas } from '@react-three/fiber';
import { Bloom, EffectComposer } from '@react-three/postprocessing';
import { Suspense, type ReactNode } from 'react';

export type GameStatus = 'idle' | 'running' | 'won' | 'lost';
export interface GameSceneProps {
  status: GameStatus;
  result?: number;
  selected?: number[];
  onSelect?: (index: number) => void;
}

interface StageProps extends GameSceneProps {
  children: ReactNode;
  label: string;
  decorativePhysics?: boolean;
  controls?: ReactNode;
}

/** The result is supplied by the server; nothing in the scene computes an outcome. */
export function GameStage({ children, label, status, result, decorativePhysics, controls }: StageProps) {
  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden', borderRadius: 18, background: '#090d1b' }} aria-label={label}>
      <Canvas shadows dpr={[1, 2]} camera={{ position: [6, 6, 8], fov: 38 }} gl={{ antialias: true }}>
        <color attach="background" args={['#090d1b']} />
        <ambientLight intensity={0.7} />
        <directionalLight position={[4, 8, 5]} intensity={2} castShadow shadow-mapSize={[1024, 1024]} />
        <pointLight position={[-4, 3, -2]} intensity={25} color="#7258ff" />
        <Suspense fallback={null}>{children}</Suspense>
        <EffectComposer><Bloom intensity={0.6} luminanceThreshold={1} mipmapBlur /></EffectComposer>
      </Canvas>
      <div style={{ position: 'absolute', bottom: 10, left: 12, color: '#b8c4dd', font: '400 11px system-ui', pointerEvents: 'none', textShadow: '0 1px 4px #000' }}>
        {decorativePhysics ? 'Физика декоративная' : 'Анимация условная'}{result !== undefined && status !== 'idle' ? ` · результат: ${result}` : ''}
      </div>
      {controls}
    </div>
  );
}

export function Floor() {
  return <mesh receiveShadow rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.12, 0]}><planeGeometry args={[20, 20]} /><meshStandardMaterial color="#10172c" roughness={0.9} /></mesh>;
}
````

## client/tailwind.config.js

````
/** @type {import('tailwindcss').Config} */
export default { content: ['./index.html', './src/**/*.{ts,tsx}'], theme: { extend: {} }, plugins: [] };
````

## client/tsconfig.json

````
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "Bundler",
    "allowImportingTsExtensions": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true
  },
  "include": ["src"]
}
````

## client/vite.config.ts

````
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://localhost:3001', '/socket.io': { target: 'http://localhost:3001', ws: true } } }
});
````

## server/FAIRNESS.md

````
# Проверка раундов и правила демо

Все суммы — виртуальные целые кредиты. Начальный баланс: 10 000 кредитов; ставка: 1–10 000; выплата ограничена 1 000 000 кредитов за раунд и округляется вниз до целого. Деньги нельзя вносить, выводить или обменивать. Сервер предназначен для локального демонстрационного использования.

## Commitment и вычисление случайности

До ставки клиент получает `serverSeedHash`, `clientSeed`, `nonce` через `GET /api/fairness` и передаёт `serverSeedHash` при запуске. Секрет серверного раунда — 32 случайных байта. Сервер публикует SHA-256 от этих байтов как 64-символьный hex и раскрывает сами байты в hex только после завершения раунда. После завершения генерируется новый seed и nonce увеличивается на 1. Клиент вправе задать `clientSeed` до начала игры. Для проверки нужно сравнить `SHA256(Buffer.from(serverSeed, 'hex'))` с ранее полученным хешем и вычислить случайные числа заново.

Для каждого числа используйте `HMAC-SHA256` с ключом `Buffer.from(serverSeed, 'hex')` и UTF-8 сообщением `${clientSeed}:${nonce}:${cursor}`, где cursor начинается с 0 и увеличивается на 1. Первые 13 hex-символов результата, интерпретированные как целое, делятся на 2^52. Это даёт u от 0 включительно до 1 исключительно. Отображаемые анимации не определяют результаты.

- Dice: `value=floor(u*10000)/100`; выигрыш строго меньше или строго больше целого target в диапазоне 2–98; число выигрышных исходов соответственно `target*100` или `9999-target*100`, множитель при выигрыше `9900/число исходов`.
- Roulette: `number=floor(u*37)`; европейские цвета. Выплата на красное/чёрное или чётное/нечётное 1.98x (ноль не относится к чётным и нечётным ставкам), на зелёное или конкретное число 35x.
- Slots: три последовательных `floor(u*6)`; три одинаковых 15x, ровно два одинаковых 1x, иначе 0.
- Wheel: `segment=floor(u*8)` и множители `[0,0,0,0,1,1,2,3]`.
- Mines: массив 0..24, на шаге i от 0 до mines−1 обменять позиции i и `i+floor(u*(25-i))`; первые mines позиций — мины. После n безопасных открытий множитель `0.99 * product((25-i)/(25-mines-i), i=0..n-1)`. Закрыть раунд можно после первого безопасного открытия; после открытия всех безопасных клеток раунд закрывается автоматически.
- Crash: точка `max(1,min(100,floor(99/(1-u))/100))`. Это индивидуальный раунд. Множитель растёт как `floor(exp(0.12 * elapsed_seconds)*100)/100`. Сервер определяет время; cashout принимается строго до времени `startedAt + ln(crashPoint)/0.12` секунд. В момент остановки seed и точка раскрываются, включая случай успешного cashout.

Локальный сервер рассчитан на демонстрацию, а не на финансовые операции. SQLite хранит секреты в незашифрованном виде на сервере, JWT_SECRET следует задать постоянным при перезапуске; без него создаётся временный секрет и прежние токены перестают работать. Администратор сервера имеет доступ к секретам, поэтому эта схема доказывает соответствие результата заранее опубликованному хешу, но не защищает от нечестного владельца, выбирающего seed или меняющего программный код.
````

## server/src/fairness.ts

````
import { createHash, createHmac, randomBytes } from 'node:crypto';

export function newSeed(): string { return randomBytes(32).toString('hex'); }
export function hashSeed(seed: string): string { return createHash('sha256').update(Buffer.from(seed, 'hex')).digest('hex'); }

// The HMAC key is the 32 raw bytes represented by serverSeed. Each draw uses
// the first 52 bits of HMAC-SHA256(clientSeed:nonce:cursor), divided by 2^52.
export function draws(serverSeed: string, clientSeed: string, nonce: number): () => number {
  let cursor = 0;
  return () => {
    const message = `${clientSeed}:${nonce}:${cursor++}`;
    const hex = createHmac('sha256', Buffer.from(serverSeed, 'hex')).update(message, 'utf8').digest('hex');
    return parseInt(hex.slice(0, 13), 16) / 0x10000000000000;
  };
}

export function minePositions(seed: string, clientSeed: string, nonce: number, count: number): number[] {
  const random = draws(seed, clientSeed, nonce);
  const positions = Array.from({ length: 25 }, (_, i) => i);
  for (let i = 0; i < count; i++) {
    const j = i + Math.floor(random() * (25 - i));
    [positions[i], positions[j]] = [positions[j], positions[i]];
  }
  return positions.slice(0, count).sort((a, b) => a - b);
}

export function crashPoint(seed: string, clientSeed: string, nonce: number): number {
  const u = draws(seed, clientSeed, nonce)();
  return Math.max(1, Math.min(100, Math.floor(99 / (1 - u)) / 100));
}

export function minesMultiplier(mines: number, safe: number): number {
  let multiplier = 0.99;
  for (let i = 0; i < safe; i++) multiplier *= (25 - i) / (25 - mines - i);
  return multiplier;
}

export function minesPayout(bet: number, mines: number, safe: number): number {
  let numerator = BigInt(bet) * 99n;
  let denominator = 100n;
  for (let i = 0; i < safe; i++) {
    numerator *= BigInt(25 - i);
    denominator *= BigInt(25 - mines - i);
  }
  return Number(numerator / denominator);
}
````

## server/src/index.ts

````
import express, { type NextFunction, type Request, type Response } from 'express';
import cors from 'cors';
import Database from 'better-sqlite3';
import { createServer } from 'node:http';
import { randomBytes, randomUUID, scryptSync, timingSafeEqual } from 'node:crypto';
import jwt from 'jsonwebtoken';
import { Server } from 'socket.io';
import { crashPoint, draws, hashSeed, minePositions, minesMultiplier, minesPayout, newSeed } from './fairness.js';
import type { Commitment, FinishedEvent, Game, Leader, Round, User } from '../../shared/types.js';

const port = Number(process.env.PORT ?? 3001);
const jwtSecret = process.env.JWT_SECRET || randomBytes(32).toString('hex');
const database = new Database(process.env.DB_PATH || 'casino.sqlite');
database.pragma('journal_mode = WAL');
database.pragma('foreign_keys = ON');
database.exec(`
  CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password TEXT NOT NULL, balance INTEGER NOT NULL CHECK(balance >= 0), next_seed TEXT NOT NULL,
    client_seed TEXT NOT NULL, nonce INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS rounds (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    game TEXT NOT NULL, status TEXT NOT NULL, bet INTEGER NOT NULL, payout INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL, finished_at INTEGER, seed TEXT NOT NULL, seed_hash TEXT NOT NULL,
    client_seed TEXT NOT NULL, nonce INTEGER NOT NULL, private_state TEXT NOT NULL, result TEXT NOT NULL);
  CREATE UNIQUE INDEX IF NOT EXISTS one_active_round ON rounds(user_id) WHERE status = 'active';
  CREATE INDEX IF NOT EXISTS user_rounds ON rounds(user_id, created_at DESC);
`);

type UserRow = { id: number; username: string; password: string; balance: number; next_seed: string; client_seed: string; nonce: number };
type RoundRow = { id: string; user_id: number; game: Game; status: 'active' | 'won' | 'lost'; bet: number; payout: number; created_at: number; finished_at: number | null; seed: string; seed_hash: string; client_seed: string; nonce: number; private_state: string; result: string };
type Json = Record<string, unknown>;
class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }
const app = express();
app.use(cors({ origin: process.env.CLIENT_ORIGIN || 'http://localhost:5173' }));
app.use(express.json({ limit: '16kb' }));
const httpServer = createServer(app);
const io = new Server(httpServer, { cors: { origin: process.env.CLIENT_ORIGIN || 'http://localhost:5173' } });

function object(value: unknown): Json {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new ApiError(400, 'Expected a JSON object');
  return value as Json;
}
function integer(value: unknown, min: number, max: number, name: string): number {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < min || value > max) throw new ApiError(400, `Invalid ${name}`);
  return value;
}
function text(value: unknown, pattern: RegExp, name: string): string {
  if (typeof value !== 'string' || !pattern.test(value)) throw new ApiError(400, `Invalid ${name}`);
  return value;
}
function currentUser(id: number): UserRow {
  const user = database.prepare('SELECT * FROM users WHERE id = ?').get(id) as UserRow | undefined;
  if (!user) throw new ApiError(401, 'Invalid token');
  return user;
}
function publicUser(user: UserRow): User { return { id: user.id, username: user.username, balance: user.balance }; }
function commitment(user: UserRow): Commitment { return { serverSeedHash: hashSeed(user.next_seed), clientSeed: user.client_seed, nonce: user.nonce }; }
function publicRound(row: RoundRow): Round {
  const result = JSON.parse(row.result) as Json;
  return { id: row.id, game: row.game, status: row.status, bet: row.bet, payout: row.payout, createdAt: row.created_at,
    finishedAt: row.finished_at, serverSeedHash: row.seed_hash, nonce: row.nonce, clientSeed: row.client_seed, result,
    ...(row.status === 'active' ? {} : { serverSeed: row.seed }) };
}
function getRound(id: string): RoundRow {
  const row = database.prepare('SELECT * FROM rounds WHERE id = ?').get(id) as RoundRow | undefined;
  if (!row) throw new ApiError(404, 'Round not found');
  return row;
}
function activeRound(userId: number): RoundRow | undefined {
  return database.prepare("SELECT * FROM rounds WHERE user_id = ? AND status = 'active'").get(userId) as RoundRow | undefined;
}
function userId(req: Request): number {
  const header = req.header('authorization');
  if (!header?.startsWith('Bearer ')) throw new ApiError(401, 'Bearer token required');
  try {
    const payload = jwt.verify(header.slice(7), jwtSecret);
    if (typeof payload !== 'object' || typeof payload.sub !== 'string' || !/^\d+$/.test(payload.sub)) throw new Error('bad token');
    const id = Number(payload.sub);
    currentUser(id);
    return id;
  } catch { throw new ApiError(401, 'Invalid token'); }
}
function token(user: UserRow): string { return jwt.sign({}, jwtSecret, { subject: String(user.id), expiresIn: '7d' }); }
function route(handler: (req: Request, res: Response) => void) {
  return (req: Request, res: Response, next: NextFunction): void => { try { handler(req, res); } catch (error) { next(error); } };
}
function passwordHash(password: string, salt = randomBytes(16).toString('hex')): string {
  return `${salt}:${scryptSync(password, salt, 64).toString('hex')}`;
}
function verifyPassword(password: string, stored: string): boolean {
  const [salt, expected] = stored.split(':');
  const actual = Buffer.from(passwordHash(password, salt).split(':')[1], 'hex');
  const original = Buffer.from(expected, 'hex');
  return original.length === actual.length && timingSafeEqual(original, actual);
}
function credentials(body: unknown): { username: string; password: string } {
  const input = object(body);
  const username = text(input.username, /^[a-zA-Z0-9_]{3,24}$/, 'username');
  const password = text(input.password, /^.{8,128}$/s, 'password');
  return { username, password };
}
function leaders(): Leader[] {
  return database.prepare(`SELECT u.username AS username, SUM(r.payout) AS totalPayout, COUNT(*) AS wins
    FROM rounds r JOIN users u ON u.id=r.user_id WHERE r.status='won'
    GROUP BY u.id ORDER BY totalPayout DESC, u.id LIMIT 10`).all() as Leader[];
}
function announce(round: RoundRow): void {
  const user = currentUser(round.user_id);
  io.to(`user:${user.id}`).emit('round:update', publicRound(round));
  io.to(`user:${user.id}`).emit('balance:update', { balance: user.balance });
  if (round.status !== 'active') {
    const event: FinishedEvent = { username: user.username, game: round.game, bet: round.bet, payout: round.payout, status: round.status };
    io.emit('game:finished', event);
    io.emit('leaderboard:update', { leaders: leaders() });
  }
}
function finish(row: RoundRow, payout: number, result: Json): RoundRow {
  const now = Date.now();
  const safePayout = Math.min(1_000_000, Math.max(0, Math.floor(payout)));
  const status = safePayout > 0 ? 'won' : 'lost';
  const update = database.prepare("UPDATE rounds SET status=?, payout=?, finished_at=?, result=? WHERE id=? AND status='active'")
    .run(status, safePayout, now, JSON.stringify(result), row.id);
  if (update.changes !== 1) throw new ApiError(409, 'Round already finished');
  database.prepare('UPDATE users SET balance=balance+?, next_seed=?, nonce=nonce+1 WHERE id=?').run(safePayout, newSeed(), row.user_id);
  return getRound(row.id);
}
function start(user: UserRow, game: Game, input: Json, privateState: Json, result: Json): RoundRow {
  const bet = integer(input.bet, 1, 10_000, 'bet');
  if (input.serverSeedHash !== hashSeed(user.next_seed)) throw new ApiError(409, 'Commitment changed or missing');
  if (activeRound(user.id)) throw new ApiError(409, 'An active round already exists');
  const debit = database.prepare('UPDATE users SET balance=balance-? WHERE id=? AND balance>=?').run(bet, user.id, bet);
  if (debit.changes !== 1) throw new ApiError(400, 'Insufficient balance');
  const id = randomUUID();
  database.prepare(`INSERT INTO rounds (id,user_id,game,status,bet,created_at,seed,seed_hash,client_seed,nonce,private_state,result)
    VALUES (?,?,?,'active',?,?,?,?,?,?,?,?)`).run(id, user.id, game, bet, Date.now(), user.next_seed, hashSeed(user.next_seed), user.client_seed, user.nonce, JSON.stringify(privateState), JSON.stringify(result));
  return getRound(id);
}
function response(row: RoundRow): { round: Round; user: User; commitment?: Commitment } {
  const user = currentUser(row.user_id);
  return { round: publicRound(row), user: publicUser(user), ...(row.status === 'active' ? {} : { commitment: commitment(user) }) };
}
function requireActive(id: number, game: Game): RoundRow {
  const row = activeRound(id);
  if (!row || row.game !== game) throw new ApiError(409, `No active ${game} round`);
  return row;
}
const red = new Set([1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36]);
function instantResult(game: Game, row: RoundRow, input: Json): { payout: number; result: Json } {
  const random = draws(row.seed, row.client_seed, row.nonce);
  if (game === 'dice') {
    const target = integer(input.target, 2, 98, 'target');
    if (input.direction !== 'under' && input.direction !== 'over') throw new ApiError(400, 'Invalid direction');
    const value = Math.floor(random() * 10_000) / 100;
    const win = input.direction === 'under' ? value < target : value > target;
    const winningOutcomes = input.direction === 'under' ? target * 100 : 9999 - target * 100;
    const multiplier = win ? 9900 / winningOutcomes : 0;
    return { payout: win ? Math.floor(row.bet * 9900 / winningOutcomes) : 0, result: { value, target, direction: input.direction, multiplier } };
  }
  if (game === 'roulette') {
    const choice = input.choice;
    if (!(choice === 'red' || choice === 'black' || choice === 'green' || choice === 'even' || choice === 'odd' || (typeof choice === 'number' && Number.isInteger(choice) && choice >= 0 && choice <= 36))) throw new ApiError(400, 'Invalid roulette choice');
    const number = Math.floor(random() * 37);
    const color = number === 0 ? 'green' : red.has(number) ? 'red' : 'black';
    const parityWin = number !== 0 && ((choice === 'even' && number % 2 === 0) || (choice === 'odd' && number % 2 === 1));
    const multiplier = choice === number || (choice === 'green' && number === 0) ? 35 : choice === color || parityWin ? 1.98 : 0;
    const payout = multiplier === 1.98 ? Math.floor(row.bet * 198 / 100) : row.bet * multiplier;
    return { payout, result: { number, color, choice, multiplier } };
  }
  if (game === 'slots') {
    const symbols = [Math.floor(random()*6), Math.floor(random()*6), Math.floor(random()*6)];
    const multiplier = symbols[0] === symbols[1] && symbols[1] === symbols[2] ? 15 : new Set(symbols).size === 2 ? 1 : 0;
    return { payout: row.bet * multiplier, result: { symbols, multiplier } };
  }
  if (game === 'wheel') {
    const segment = Math.floor(random()*8);
    const multiplier = [0,0,0,0,1,1,2,3][segment];
    return { payout: row.bet * multiplier, result: { segment, multiplier } };
  }
  throw new ApiError(404, 'Unknown game');
}
function crashDeadline(row: RoundRow): number {
  const point = crashPoint(row.seed, row.client_seed, row.nonce);
  return row.created_at + Math.log(point) / 0.12 * 1000;
}
function expireCrash(id: string): RoundRow | undefined {
  const result = database.transaction(() => {
    const row = getRound(id);
    if (row.status !== 'active' || row.game !== 'crash' || Date.now() < crashDeadline(row)) return undefined;
    return finish(row, 0, { startedAt: row.created_at, crashPoint: crashPoint(row.seed, row.client_seed, row.nonce), multiplier: 0 });
  }).immediate();
  if (result) announce(result);
  return result;
}
function scheduleCrash(row: RoundRow): void {
  const delay = Math.max(0, Math.ceil(crashDeadline(row) - Date.now()));
  setTimeout(() => { if (!expireCrash(row.id)) { const fresh = getRound(row.id); if (fresh.status === 'active') scheduleCrash(fresh); } }, delay);
}
function expireUserCrash(id: number): void {
  const row = activeRound(id);
  if (row?.game === 'crash') expireCrash(row.id);
}

app.post('/api/auth/register', route((req, res) => {
  const { username, password } = credentials(req.body);
  if (database.prepare('SELECT 1 FROM users WHERE username = ?').get(username)) throw new ApiError(409, 'Username already taken');
  const result = database.prepare('INSERT INTO users (username,password,balance,next_seed,client_seed) VALUES (?,?,?,?,?)')
    .run(username, passwordHash(password), 10_000, newSeed(), randomBytes(16).toString('hex'));
  const user = currentUser(Number(result.lastInsertRowid));
  res.status(201).json({ token: token(user), user: publicUser(user) });
}));
app.post('/api/auth/login', route((req, res) => {
  const { username, password } = credentials(req.body);
  const user = database.prepare('SELECT * FROM users WHERE username=?').get(username) as UserRow | undefined;
  if (!user || !verifyPassword(password, user.password)) throw new ApiError(401, 'Invalid credentials');
  res.json({ token: token(user), user: publicUser(user) });
}));
app.get('/api/me', route((req, res) => { const id = userId(req); expireUserCrash(id); res.json({ user: publicUser(currentUser(id)) }); }));
app.get('/api/fairness', route((req, res) => { const id = userId(req); expireUserCrash(id); res.json({ commitment: commitment(currentUser(id)) }); }));
app.post('/api/fairness/client-seed', route((req, res) => {
  const id = userId(req); expireUserCrash(id);
  const seed = text(object(req.body).clientSeed, /^[A-Za-z0-9_-]{1,64}$/, 'client seed');
  const updated = database.transaction(() => {
    if (activeRound(id)) throw new ApiError(409, 'Round is active');
    database.prepare('UPDATE users SET client_seed=? WHERE id=?').run(seed, id);
    return commitment(currentUser(id));
  }).immediate();
  res.json({ commitment: updated });
}));
app.get('/api/active', route((req, res) => { const id = userId(req); expireUserCrash(id); const row = activeRound(id); res.json({ round: row ? publicRound(row) : null }); }));
app.get('/api/history', route((req, res) => {
  const id = userId(req); expireUserCrash(id);
  const rows = database.prepare("SELECT * FROM rounds WHERE user_id=? AND status != 'active' ORDER BY created_at DESC, rowid DESC LIMIT 100").all(id) as RoundRow[];
  res.json({ rounds: rows.map(publicRound) });
}));
app.get('/api/leaderboard', route((_req, res) => { res.json({ leaders: leaders() }); }));
app.post('/api/games/:game/play', route((req, res) => {
  const id = userId(req); expireUserCrash(id);
  const game = req.params.game as Game;
  if (!['dice','roulette','slots','wheel'].includes(game)) throw new ApiError(404, 'Unknown instant game');
  const input = object(req.body);
  const row = database.transaction(() => {
    const started = start(currentUser(id), game, input, {}, {});
    const { payout, result } = instantResult(game, started, input);
    return finish(started, payout, result);
  }).immediate();
  announce(row); res.json(response(row));
}));
app.post('/api/games/mines/start', route((req, res) => {
  const id = userId(req); expireUserCrash(id); const input = object(req.body);
  const count = integer(input.mines, 1, 24, 'mines');
  const row = database.transaction(() => start(currentUser(id), 'mines', input, { mines: count, revealed: [] }, { mines: count, revealed: [], multiplier: 1 })).immediate();
  announce(row); res.json(response(row));
}));
app.post('/api/games/mines/reveal', route((req, res) => {
  const id = userId(req); const index = integer(object(req.body).index, 0, 24, 'index');
  const row = database.transaction(() => {
    const active = requireActive(id, 'mines');
    const state = JSON.parse(active.private_state) as { mines: number; revealed: number[] };
    if (state.revealed.includes(index)) throw new ApiError(409, 'Tile already revealed');
    const positions = minePositions(active.seed, active.client_seed, active.nonce, state.mines);
    if (positions.includes(index)) return finish(active, 0, { mines: state.mines, revealed: [...state.revealed, index], minePositions: positions, multiplier: 0 });
    const revealed = [...state.revealed, index];
    const multiplier = minesMultiplier(state.mines, revealed.length);
    if (revealed.length === 25 - state.mines) return finish(active, minesPayout(active.bet, state.mines, revealed.length), { mines: state.mines, revealed, minePositions: positions, multiplier });
    database.prepare('UPDATE rounds SET private_state=?, result=? WHERE id=?').run(JSON.stringify({ mines: state.mines, revealed }), JSON.stringify({ mines: state.mines, revealed, multiplier }), active.id);
    return getRound(active.id);
  }).immediate();
  announce(row); res.json(response(row));
}));
app.post('/api/games/mines/cashout', route((req, res) => {
  const id = userId(req);
  const row = database.transaction(() => {
    const active = requireActive(id, 'mines');
    const state = JSON.parse(active.private_state) as { mines: number; revealed: number[] };
    if (!state.revealed.length) throw new ApiError(400, 'Reveal at least one safe tile');
    const multiplier = minesMultiplier(state.mines, state.revealed.length);
    return finish(active, minesPayout(active.bet, state.mines, state.revealed.length), { mines: state.mines, revealed: state.revealed, minePositions: minePositions(active.seed, active.client_seed, active.nonce, state.mines), multiplier });
  }).immediate();
  announce(row); res.json(response(row));
}));
app.post('/api/games/crash/start', route((req, res) => {
  const id = userId(req); expireUserCrash(id); const input = object(req.body);
  const row = database.transaction(() => {
    const active = start(currentUser(id), 'crash', input, {}, {});
    database.prepare('UPDATE rounds SET result=? WHERE id=?').run(JSON.stringify({ startedAt: active.created_at }), active.id);
    return getRound(active.id);
  }).immediate();
  announce(row); scheduleCrash(row); res.json(response(row));
}));
app.post('/api/games/crash/cashout', route((req, res) => {
  const id = userId(req); expireUserCrash(id);
  const row = database.transaction(() => {
    const active = requireActive(id, 'crash');
    if (Date.now() >= crashDeadline(active)) return finish(active, 0, { startedAt: active.created_at, crashPoint: crashPoint(active.seed, active.client_seed, active.nonce), multiplier: 0 });
    const hundredths = Math.min(10000, Math.floor(Math.exp(0.12 * (Date.now() - active.created_at) / 1000) * 100));
    const multiplier = hundredths / 100;
    return finish(active, Math.floor(active.bet * hundredths / 100), { startedAt: active.created_at, crashPoint: crashPoint(active.seed, active.client_seed, active.nonce), multiplier });
  }).immediate();
  announce(row); res.json(response(row));
}));
io.use((socket, next) => {
  try {
    const payload = jwt.verify(String(socket.handshake.auth.token ?? ''), jwtSecret);
    if (typeof payload !== 'object' || typeof payload.sub !== 'string' || !/^\d+$/.test(payload.sub)) throw new Error('bad token');
    currentUser(Number(payload.sub));
    socket.data.userId = Number(payload.sub);
    next();
  } catch { next(new Error('Invalid token')); }
});
io.on('connection', socket => { socket.join(`user:${Number(socket.data.userId)}`); });
app.use((error: unknown, _req: Request, res: Response, _next: NextFunction) => {
  if (error instanceof ApiError) { res.status(error.status).json({ error: error.message }); return; }
  if (error instanceof SyntaxError) { res.status(400).json({ error: 'Invalid JSON' }); return; }
  console.error(error); res.status(500).json({ error: 'Internal server error' });
});
const activeCrashes = database.prepare("SELECT * FROM rounds WHERE status='active' AND game='crash'").all() as RoundRow[];
for (const row of activeCrashes) { if (!expireCrash(row.id)) scheduleCrash(row); }
httpServer.listen(port, () => console.log(`Virtual casino API listening on ${port}`));
````

## server/test/smoke.ts

````
import assert from 'node:assert/strict';
import { createHash, createHmac, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import Database from 'better-sqlite3';
import { io, type Socket } from 'socket.io-client';
import { setTimeout as delay } from 'node:timers/promises';
import type { Commitment, Round, User } from '../../shared/types.js';

const directory = mkdtempSync(join(tmpdir(), 'casino-smoke-'));
const dbPath = join(directory, 'test.sqlite');
const port = 24000 + Math.floor(Math.random() * 10000);
let server = spawn(process.execPath, ['--import', 'tsx', 'src/index.ts'], {
  env: { ...process.env, PORT: String(port), DB_PATH: dbPath, JWT_SECRET: 'smoke-test-secret' }, stdio: ['ignore', 'pipe', 'pipe']
});
server.stderr.pipe(process.stderr);
let auth = '';
let socket: Socket | undefined;
async function request<T>(path: string, body?: object): Promise<{ status: number; data: T }> {
  const res = await fetch(`http://127.0.0.1:${port}${path}`, {
    method: body ? 'POST' : 'GET', headers: { 'content-type': 'application/json', ...(auth ? { authorization: `Bearer ${auth}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {})
  });
  return { status: res.status, data: await res.json() as T };
}
function digest(seed: string): string { return createHash('sha256').update(Buffer.from(seed, 'hex')).digest('hex'); }
function randomAt(seed: string, clientSeed: string, nonce: number, cursor = 0): number {
  const hex = createHmac('sha256', Buffer.from(seed, 'hex')).update(`${clientSeed}:${nonce}:${cursor}`).digest('hex');
  return parseInt(hex.slice(0, 13), 16) / 2 ** 52;
}
function findSeed(clientSeed: string, nonce: number, predicate: (u: number) => boolean): string {
  for (;;) { const seed = randomBytes(32).toString('hex'); if (predicate(randomAt(seed, clientSeed, nonce))) return seed; }
}
type Response = { round: Round; user: User; commitment?: Commitment };
async function fair(): Promise<Commitment> { return (await request<{ commitment: Commitment }>('/api/fairness')).data.commitment; }
function verify(round: Round, old: Commitment): void {
  assert.ok(round.serverSeed);
  assert.equal(round.serverSeedHash, old.serverSeedHash);
  assert.equal(round.clientSeed, old.clientSeed);
  assert.equal(round.nonce, old.nonce);
  assert.equal(digest(round.serverSeed), old.serverSeedHash);
}
try {
  await Promise.race([once(server.stdout, 'data'), once(server, 'exit').then(() => { throw new Error('Server exited early'); })]);
  const unauth = await request('/api/me'); assert.equal(unauth.status, 401);
  const registration = await request<{ token: string; user: User }>('/api/auth/register', { username: 'tester', password: 'password123' });
  assert.equal(registration.status, 201); assert.equal(registration.data.user.balance, 10000); auth = registration.data.token;
  const login = await request<{ token: string }>('/api/auth/login', { username: 'tester', password: 'password123' }); assert.equal(login.status, 200);
  assert.equal((await request('/api/auth/login', { username: 'tester', password: 'wrongpass' })).status, 401);
  const connection = io(`http://127.0.0.1:${port}`, { auth: { token: auth }, transports: ['websocket'] });
  socket = connection;
  await new Promise<void>((resolve, reject) => { connection.once('connect', resolve); connection.once('connect_error', reject); });
  let commit = await fair();
  const finishEvent = new Promise<Record<string, unknown>>(resolve => connection.once('game:finished', resolve));
  const dice = await request<Response>('/api/games/dice/play', { bet: 100, serverSeedHash: commit.serverSeedHash, target: 50, direction: 'under' });
  assert.equal(dice.status, 200); verify(dice.data.round, commit);
  assert.equal(dice.data.round.result.value, Math.floor(randomAt(dice.data.round.serverSeed!, commit.clientSeed, commit.nonce) * 10000) / 100);
  const event = await finishEvent; assert.equal(event.game, 'dice'); assert.equal('serverSeed' in event, false);
  commit = await fair();
  const duplicate = await Promise.all([request<Response>('/api/games/slots/play', { bet: 10, serverSeedHash: commit.serverSeedHash }), request<Response>('/api/games/slots/play', { bet: 10, serverSeedHash: commit.serverSeedHash })]);
  assert.deepEqual(duplicate.map(r => r.status).sort(), [200, 409]);
  verify(duplicate.find(r => r.status === 200)!.data.round, commit);
  commit = await fair();
  const insufficientBefore = (await request<{ user: User }>('/api/me')).data.user.balance;
  const invalid = await request('/api/games/dice/play', { bet: 10, serverSeedHash: commit.serverSeedHash, target: 100, direction: 'under' });
  assert.equal(invalid.status, 400); assert.equal((await request<{ user: User }>('/api/me')).data.user.balance, insufficientBefore);
  const db = new Database(dbPath);
  const zeroSeed = findSeed(commit.clientSeed, commit.nonce, u => Math.floor(u * 37) === 0);
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(zeroSeed, registration.data.user.id);
  commit = await fair();
  const zero = await request<Response>('/api/games/roulette/play', { bet: 10, serverSeedHash: commit.serverSeedHash, choice: 'even' });
  assert.equal(zero.status, 200); assert.equal(zero.data.round.result.number, 0); assert.equal(zero.data.round.payout, 0); verify(zero.data.round, commit);
  commit = await fair();
  const evenSeed = findSeed(commit.clientSeed, commit.nonce, u => { const n = Math.floor(u * 37); return n > 0 && n % 2 === 0; });
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(evenSeed, registration.data.user.id);
  commit = await fair();
  const even = await request<Response>('/api/games/roulette/play', { bet: 100, serverSeedHash: commit.serverSeedHash, choice: 'even' });
  assert.equal(even.data.round.payout, 198); verify(even.data.round, commit);
  commit = await fair();
  const wheel = await request<Response>('/api/games/wheel/play', { bet: 10, serverSeedHash: commit.serverSeedHash });
  assert.equal(wheel.status, 200); verify(wheel.data.round, commit);
  assert.equal(wheel.data.round.result.segment, Math.floor(randomAt(wheel.data.round.serverSeed!, commit.clientSeed, commit.nonce) * 8));
  commit = await fair();
  const mineSeed = findSeed(commit.clientSeed, commit.nonce, u => Math.floor(u * 25) !== 0);
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(mineSeed, registration.data.user.id);
  commit = await fair();
  const mines = await request<Response>('/api/games/mines/start', { bet: 100, mines: 1, serverSeedHash: commit.serverSeedHash });
  assert.equal(mines.status, 200); assert.equal(mines.data.round.serverSeed, undefined); assert.equal('minePositions' in mines.data.round.result, false);
  assert.equal((await request<{ round: Round }>('/api/active')).data.round.id, mines.data.round.id);
  assert.equal((await request('/api/fairness/client-seed', { clientSeed: 'changed' })).status, 409);
  const reveal = await request<Response>('/api/games/mines/reveal', { index: 0 }); assert.equal(reveal.status, 200); assert.equal(reveal.data.round.status, 'active');
  assert.equal((await request('/api/games/mines/reveal', { index: 0 })).status, 409);
  const cashout = await request<Response>('/api/games/mines/cashout', {}); assert.equal(cashout.status, 200); verify(cashout.data.round, commit);
  assert.deepEqual(cashout.data.round.result.minePositions, [Math.floor(randomAt(mineSeed, commit.clientSeed, commit.nonce) * 25)]);
  commit = await fair();
  const crashSeed = findSeed(commit.clientSeed, commit.nonce, u => u < 0.01);
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(crashSeed, registration.data.user.id);
  commit = await fair();
  const crashUpdate = new Promise<Round>((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Crash auto-settlement timeout')), 3000);
    connection.on('round:update', (round: Round) => { if (round.game === 'crash' && round.status !== 'active') { clearTimeout(timeout); resolve(round); } });
  });
  const crash = await request<Response>('/api/games/crash/start', { bet: 10, serverSeedHash: commit.serverSeedHash });
  assert.equal(crash.status, 200); assert.equal(crash.data.round.serverSeed, undefined);
  const crashed = await crashUpdate; assert.equal(crashed.status, 'lost'); verify(crashed, commit);
  assert.equal((await request<{ round: Round | null }>('/api/active')).data.round, null);
  commit = await fair();
  const cashoutSeed = findSeed(commit.clientSeed, commit.nonce, u => u > 0.5 && u < 0.6);
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(cashoutSeed, registration.data.user.id);
  commit = await fair();
  const running = await request<Response>('/api/games/crash/start', { bet: 10, serverSeedHash: commit.serverSeedHash });
  assert.equal(running.data.round.status, 'active');
  const crashCashout = await request<Response>('/api/games/crash/cashout', {});
  assert.equal(crashCashout.status, 200); assert.equal(crashCashout.data.round.status, 'won'); verify(crashCashout.data.round, commit);
  commit = await fair();
  const restartSeed = findSeed(commit.clientSeed, commit.nonce, u => { const point = Math.floor(99 / (1 - u)) / 100; return point >= 1.08 && point <= 1.12; });
  db.prepare('UPDATE users SET next_seed=? WHERE id=?').run(restartSeed, registration.data.user.id);
  commit = await fair();
  const interrupted = await request<Response>('/api/games/crash/start', { bet: 10, serverSeedHash: commit.serverSeedHash });
  assert.equal(interrupted.data.round.status, 'active');
  connection.disconnect();
  server.kill('SIGTERM'); await once(server, 'exit');
  await delay(1100);
  server = spawn(process.execPath, ['--import', 'tsx', 'src/index.ts'], { env: { ...process.env, PORT: String(port), DB_PATH: dbPath, JWT_SECRET: 'smoke-test-secret' }, stdio: ['ignore', 'pipe', 'pipe'] });
  server.stderr.pipe(process.stderr);
  await Promise.race([once(server.stdout, 'data'), once(server, 'exit').then(() => { throw new Error('Server restart failed'); })]);
  assert.equal((await request<{ round: Round | null }>('/api/active')).data.round, null);
  const history = (await request<{ rounds: Round[] }>('/api/history')).data.rounds;
  const recovered = history.find(round => round.id === interrupted.data.round.id);
  assert.ok(recovered); assert.equal(recovered.status, 'lost'); verify(recovered, commit);
  assert.ok(history.length >= 9);
  assert.ok((await request<{ leaders: unknown[] }>('/api/leaderboard')).data.leaders.length >= 1);
  db.close();
  console.log('Smoke passed: auth, all games, fairness, concurrent spend, mines secrecy, crash cashout and restart, and sockets.');
} finally {
  socket?.disconnect();
  server.kill('SIGTERM');
  if (server.exitCode === null && server.signalCode === null) await once(server, 'exit');
  rmSync(directory, { recursive: true, force: true });
}
````

## server/tsconfig.json

````
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "esModuleInterop": true,
    "skipLibCheck": true,
    "noEmit": true,
    "types": ["node"]
  },
  "include": ["src/**/*.ts", "test/**/*.ts", "../shared/**/*.ts"]
}
````

## shared/types.ts

````
export type Game = 'mines' | 'crash' | 'dice' | 'roulette' | 'slots' | 'wheel';
export type RoundStatus = 'active' | 'won' | 'lost';
export interface User { id: number; username: string; balance: number }
export interface Commitment { serverSeedHash: string; nonce: number; clientSeed: string }
export interface Round {
  id: string;
  game: Game;
  status: RoundStatus;
  bet: number;
  payout: number;
  createdAt: number;
  finishedAt: number | null;
  serverSeedHash: string;
  nonce: number;
  clientSeed: string;
  result: Record<string, unknown>;
  serverSeed?: string;
}
export interface Leader { username: string; totalPayout: number; wins: number }
export interface FinishedEvent { username: string; game: Game; bet: number; payout: number; status: RoundStatus }
````

## tools/build_source_bundle.py

````
"""Build a readable source listing from file names supplied on standard input."""
import sys

source_paths = sorted(line.strip() for line in sys.stdin if line.strip())
first = ["client/package.json", "server/package.json"]
last = ["README.md"]
files = first + [path for path in source_paths if path not in first + last] + last
with open("PROJECT_FILES.md", "w", encoding="utf-8") as output:
    output.write("# Дерево файлов\n\n```text\n")
    output.write("\n".join(files))
    output.write("\n```\n\n")
    for path in files:
        with open(path, encoding="utf-8") as source:
            content = source.read()
        output.write(f"## {path}\n\n````\n{content}")
        if not content.endswith("\n"):
            output.write("\n")
        output.write("````\n\n")
    output.write("# Запуск\n\nЗапустите сервер и клиент в двух терминалах командами из README.\n")
print(f"Wrote PROJECT_FILES.md with {len(files)} source files")
````

## README.md

````
# Dragon Demo

Локальная демонстрация игровых механик на виртуальных кредитах. Пополнение, вывод, обмен и работа с реальными деньгами отсутствуют. Этот проект предназначен для разработки и демонстрации, **не для производственного развёртывания или денежных ставок**.

## Требования

Node.js 20 или новее, npm и средства сборки для `better-sqlite3`, если для вашей платформы нет готового бинарного пакета.

## Запуск

В первом терминале:

```sh
cd server
npm install
JWT_SECRET="local-development-secret-change-me" npm run dev
```

Во втором терминале:

```sh
cd client
npm install
npm run dev
```

Откройте адрес, напечатанный Vite (обычно http://localhost:5173). На странице создайте профиль: имя из 3–24 латинских букв, цифр или `_`, пароль 8–128 символов. SQLite по умолчанию создаёт `server/casino.sqlite`; `DB_PATH` меняет путь. Задайте постоянный `JWT_SECRET`, иначе при перезапуске сервер создаст новый и старый токен перестанет действовать. Установки хранятся в localStorage браузера, включая JWT и копию баланса. Источник истины для баланса и исходов — сервер.

## Проверки

```sh
cd server && npm run build && npm test
cd ../client && npm run build
```

Серверный smoke-тест проверяет авторизацию, игры, транзакции, commit/reveal и WebSocket. Сборка клиента проверяет TypeScript и сборку Vite. Эти проверки не заменяют ручную проверку WebGL, доступности и производительности на целевых устройствах.

## Как устроено

- `client/src/games/<игра>/`: сцена и локальные модули визуализации каждой из шести игр.
- `client/src/{components,hooks,lib,pages,store,styles,three}`: оболочка, клиент API, Zustand с persist, экраны и общие 3D-компоненты. Несуществующая пустая папка `components` не требуется для запуска.
- `server/src/index.ts`: Express, SQLite-транзакции, маршруты игр и Socket.IO.
- `server/src/fairness.ts`: генератор и вычисления на сервере.
- `shared/types.ts`: общие типы контрактов.
- `server/FAIRNESS.md`: точные правила, алгоритм генератора и порядок проверки исходов.

Для новой игры добавьте проверку входных параметров и серверный расчёт в `server/src/index.ts`, используйте функции RNG из `server/src/fairness.ts`, расширьте типы `shared/types.ts`, добавьте клиентский каталог со сценой и зарегистрируйте игру в `client/src/lib/games.ts` и `client/src/pages/Game.tsx`. Добавьте тесты до использования.

## 2D-режим и ограничения

Кнопка «Переключить в 2D» находится на экране каждой игры и сохраняет настройку; при отсутствии WebGL 2D-режим выбирается автоматически. В Mines плитки доступны и в 2D. При сбое рендера предусмотрен переход к 2D.

Результат каждого раунда определяет сервер. Физика Rapier и анимации иллюстрируют игру: положение выпавшей грани кубика, шарика, барабанов и указателя не гарантирует совпадения с серверным исходом. Полноценная покадровая постановка каждого исхода, профилирование 60 FPS, надёжное восстановление WebGL-контекста и браузерные сквозные тесты не выполнены. Crash является индивидуальным, а не общим многопользовательским раундом. Автозабор отправляется браузером и зависит от задержки сети и работы вкладки.

Интерфейс проверяет совпадение SHA-256 хеша с раскрытым server seed. Для полной проверки результата следуйте `server/FAIRNESS.md`. Это подтверждает соответствие раскрытого seed предварительному commitment, но не защищает от недобросовестного оператора, контролирующего сервер и выбор seed. Демо не содержит необходимых для production средств защиты: полноценного управления сессиями, rate limiting, безопасного хранения токенов, мониторинга, резервирования и независимого аудита.
````

# Запуск

Запустите сервер и клиент в двух терминалах командами из README.
