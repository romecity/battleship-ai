// game3d.js - 3D ocean Battleship client state machine.
// Phases: placement -> battle (Classic or Salvo) -> over, plus a separate
// spectator (AI vs AI) view. Uses Three.js + OrbitControls via CDN import map.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { Sound } from "./sound.js";

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------
// Opponent identities: each difficulty is a different strategy, so each gets
// a themed persona. The displayed opponent name depends on the chosen
// difficulty; "Admiral Bayes" is the probability (Hard) agent.
const OPPONENTS = {
    easy:   { name: "Ensign Random",       blurb: "fires blind" },
    medium: { name: "Lieutenant Hunter",   blurb: "hunts and targets" },
    hard:   { name: "Admiral Bayes",       blurb: "reasons with probability" },
};

// The active opponent's display name. Updated when a game starts with the
// selected difficulty. Defaults to the Hard persona.
let AI_NAME = "Admiral Bayes";

function opponentFor(difficulty) {
    return (OPPONENTS[String(difficulty).toLowerCase()] || OPPONENTS.hard);
}

// A short line of personality when the opponent sinks one of your ships.
function sinkTaunt(shipName) {
    const lines = [
        `${AI_NAME} sank your ${shipName}!`,
        `${AI_NAME} sends your ${shipName} to the depths.`,
        `Direct hit! Your ${shipName} is lost to ${AI_NAME}.`,
    ];
    return lines[Math.floor(Math.random() * lines.length)];
}

const GRID = 10;
const TILE = 1.0;
const GAP = 2.5;
const BOARD_SPAN = GRID * TILE;

// Board origins: enemy / side-B on the left, player / side-A on the right.
const ENEMY_X0 = -(BOARD_SPAN + GAP / 2);
const PLAYER_X0 = GAP / 2;

const COLORS = {
    water: 0x1b4965,
    enemyTile: 0x2a6f97,
    playerTile: 0x274156,
    hit: 0xef476f,
    miss: 0xcae9ff,
    sunk: 0x8b1e3f,
    ship: 0x6b7a8f,
    shipDark: 0x4a5663,
    highlight: 0xffd166,
    ghostOk: 0x06d6a0,
    ghostBad: 0xef476f,
    pending: 0xffd166,
};

// Fleet mirrors ships.py exactly so the ship string always matches a server
// ship name. Legality is still re-checked server-side; this is UI-only.
const FLEET = [
    ["Carrier", 5],
    ["Battleship", 4],
    ["Cruiser", 3],
    ["Submarine", 3],
    ["Destroyer", 2],
];

// ---------------------------------------------------------------------------
// Scene setup
// ---------------------------------------------------------------------------
const container = document.getElementById("scene-container");
const loading = document.getElementById("loading");

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x050b14);
scene.fog = new THREE.Fog(0x050b14, 28, 60);

const camera = new THREE.PerspectiveCamera(
    50, container.clientWidth / container.clientHeight, 0.1, 200
);
camera.position.set(0, 20, 24);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setSize(container.clientWidth, container.clientHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
container.appendChild(renderer.domElement);
loading.style.display = "none";

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.maxPolarAngle = Math.PI / 2.1;
controls.minDistance = 12;
controls.maxDistance = 48;
controls.target.set(0, 0, 0);

// ---------------------------------------------------------------------------
// Lighting
// ---------------------------------------------------------------------------
const ambient = new THREE.AmbientLight(0x6688aa, 0.6);
scene.add(ambient);

const sun = new THREE.DirectionalLight(0xffffff, 1.1);
sun.position.set(-10, 25, 12);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
sun.shadow.camera.left = -30;
sun.shadow.camera.right = 30;
sun.shadow.camera.top = 30;
sun.shadow.camera.bottom = -30;
scene.add(sun);

const rim = new THREE.DirectionalLight(0x5fa8d3, 0.4);
rim.position.set(10, 8, -12);
scene.add(rim);

// ---------------------------------------------------------------------------
// Animated ocean
// ---------------------------------------------------------------------------
const oceanGeo = new THREE.PlaneGeometry(120, 120, 80, 80);
oceanGeo.rotateX(-Math.PI / 2);
const oceanMat = new THREE.MeshStandardMaterial({
    color: COLORS.water,
    metalness: 0.2,
    roughness: 0.6,
    transparent: true,
    opacity: 0.92,
});
const ocean = new THREE.Mesh(oceanGeo, oceanMat);
ocean.position.y = -0.4;
ocean.receiveShadow = true;
scene.add(ocean);

const oceanBase = oceanGeo.attributes.position.array.slice();

function animateOcean(t) {
    const pos = oceanGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
        const x = oceanBase[i * 3];
        const z = oceanBase[i * 3 + 2];
        const y = Math.sin(x * 0.3 + t) * 0.18 + Math.cos(z * 0.4 + t * 0.8) * 0.18;
        pos.setY(i, y);
    }
    pos.needsUpdate = true;
    oceanGeo.computeVertexNormals();
}

// ---------------------------------------------------------------------------
// Board construction
// ---------------------------------------------------------------------------
const enemyTiles = [];
const playerTiles = [];
// The heatmap is the opponent AI's belief about where the PLAYER's ships are,
// so it is drawn over the player board, not the enemy board.
const playerHeatTiles = [];

function tileWorldPos(board, r, c) {
    const x0 = board === "enemy" ? ENEMY_X0 : PLAYER_X0;
    const x = x0 + c * TILE + TILE / 2;
    const z = -(BOARD_SPAN / 2) + r * TILE + TILE / 2;
    return { x, z };
}

function buildBoard(board) {
    const tiles = [];
    const tileColor = board === "enemy" ? COLORS.enemyTile : COLORS.playerTile;
    for (let r = 0; r < GRID; r++) {
        const row = [];
        for (let c = 0; c < GRID; c++) {
            const geo = new THREE.BoxGeometry(TILE * 0.94, 0.12, TILE * 0.94);
            const mat = new THREE.MeshStandardMaterial({
                color: tileColor,
                metalness: 0.1,
                roughness: 0.8,
                transparent: true,
                opacity: 0.55,
            });
            const mesh = new THREE.Mesh(geo, mat);
            const { x, z } = tileWorldPos(board, r, c);
            mesh.position.set(x, 0.06, z);
            mesh.receiveShadow = true;
            mesh.userData = { board, r, c };
            scene.add(mesh);
            row.push(mesh);
        }
        tiles.push(row);
    }
    return tiles;
}

function buildHeatOverlay() {
    for (let r = 0; r < GRID; r++) {
        const row = [];
        for (let c = 0; c < GRID; c++) {
            const geo = new THREE.PlaneGeometry(TILE * 0.92, TILE * 0.92);
            geo.rotateX(-Math.PI / 2);
            const mat = new THREE.MeshBasicMaterial({
                color: 0xffd166,
                transparent: true,
                opacity: 0.0,
                depthWrite: false,
            });
            const mesh = new THREE.Mesh(geo, mat);
            const { x, z } = tileWorldPos("player", r, c);
            mesh.position.set(x, 0.14, z);
            scene.add(mesh);
            row.push(mesh);
        }
        playerHeatTiles.push(row);
    }
}

function addBoardFrame(board) {
    const x0 = board === "enemy" ? ENEMY_X0 : PLAYER_X0;
    const mat = new THREE.LineBasicMaterial({ color: 0x5fa8d3 });
    const pts = [];
    const z0 = -BOARD_SPAN / 2;
    pts.push(new THREE.Vector3(x0, 0.13, z0));
    pts.push(new THREE.Vector3(x0 + BOARD_SPAN, 0.13, z0));
    pts.push(new THREE.Vector3(x0 + BOARD_SPAN, 0.13, z0 + BOARD_SPAN));
    pts.push(new THREE.Vector3(x0, 0.13, z0 + BOARD_SPAN));
    pts.push(new THREE.Vector3(x0, 0.13, z0));
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    scene.add(new THREE.Line(geo, mat));
}

// ---------------------------------------------------------------------------
// Ship meshes
// ---------------------------------------------------------------------------
// Ship groups per board origin, so spectator mode can draw both fleets.
const shipMeshes = { player: [], enemy: [] };

function makeShipMesh(size, horizontal) {
    const group = new THREE.Group();
    const length = size * TILE * 0.9;
    // Wider hull for the big carrier, narrower for the small destroyer, so
    // each ship class reads as a distinct silhouette.
    const width = TILE * (size >= 5 ? 0.7 : size <= 2 ? 0.42 : 0.55);

    const hullMat = new THREE.MeshStandardMaterial({
        color: COLORS.shipDark, metalness: 0.4, roughness: 0.5,
    });
    const deckMat = new THREE.MeshStandardMaterial({
        color: COLORS.ship, metalness: 0.3, roughness: 0.6,
    });
    const gunMat = new THREE.MeshStandardMaterial({
        color: 0x3a4653, metalness: 0.5, roughness: 0.4,
    });

    // Hull (common to all)
    const hull = new THREE.Mesh(
        new THREE.BoxGeometry(length, 0.28, width), hullMat);
    hull.castShadow = true;
    group.add(hull);

    const addBox = (w, h, d, x, y, mat) => {
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat || deckMat);
        m.position.set(x, y, 0);
        m.castShadow = true;
        group.add(m);
        return m;
    };

    if (size >= 5) {
        // CARRIER: long flat flight deck + small island tower offset to side.
        const flight = addBox(length * 0.96, 0.12, width * 0.9, 0, 0.22);
        const island = new THREE.Mesh(
            new THREE.BoxGeometry(length * 0.12, 0.34, width * 0.3), deckMat);
        island.position.set(length * 0.18, 0.46, width * 0.28);
        island.castShadow = true;
        group.add(island);
    } else if (size === 4) {
        // BATTLESHIP: raised deck, twin towers, fore/aft gun turrets.
        addBox(length * 0.8, 0.18, width * 0.6, 0, 0.22);
        addBox(width * 0.5, 0.34, width * 0.4, -length * 0.1, 0.46);
        addBox(width * 0.45, 0.28, width * 0.35, length * 0.12, 0.42);
        addBox(width * 0.5, 0.16, width * 0.5, length * 0.34, 0.3, gunMat);  // fore gun
        addBox(width * 0.5, 0.16, width * 0.5, -length * 0.34, 0.3, gunMat); // aft gun
    } else if (size === 3) {
        // CRUISER / SUBMARINE: mid deck + single tower.
        addBox(length * 0.78, 0.18, width * 0.6, 0, 0.22);
        addBox(width * 0.5, 0.3, width * 0.4, 0, 0.42);
    } else {
        // DESTROYER: compact, low profile, single small bridge.
        addBox(length * 0.7, 0.14, width * 0.6, 0, 0.18);
        addBox(width * 0.6, 0.22, width * 0.5, 0, 0.32);
    }

    if (!horizontal) group.rotation.y = Math.PI / 2;
    return group;
}

function disposeGroup(group) {
    group.traverse(o => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) o.material.dispose();
    });
}

function placeShips(board, ships) {
    const list = shipMeshes[board];
    list.forEach(m => { scene.remove(m); disposeGroup(m); });
    list.length = 0;

    ships.forEach(ship => {
        const cells = ship.cells;
        const horizontal = cells.length > 1 && cells[0][0] === cells[1][0];
        const first = cells[0];
        const last = cells[cells.length - 1];
        const midR = (first[0] + last[0]) / 2;
        const midC = (first[1] + last[1]) / 2;
        const { x, z } = tileWorldPos(board, midR, midC);

        const mesh = makeShipMesh(ship.size, horizontal);
        mesh.position.set(x, 0.28, z);
        mesh.userData.shipName = ship.name;
        if (ship.sunk) {
            mesh.traverse(o => {
                if (o.material) o.material.color.setHex(COLORS.sunk);
            });
            mesh.position.y = -0.5;
        }
        scene.add(mesh);
        list.push(mesh);
    });
}

// ---------------------------------------------------------------------------
// Markers
// ---------------------------------------------------------------------------
const markerGroup = new THREE.Group();
scene.add(markerGroup);

function clearMarkers() {
    while (markerGroup.children.length) {
        const m = markerGroup.children[0];
        markerGroup.remove(m);
        if (m.geometry) m.geometry.dispose();
        if (m.material) m.material.dispose();
    }
}

function addMarker(board, r, c, kind) {
    const { x, z } = tileWorldPos(board, r, c);
    let mesh;
    if (kind === "miss") {
        const geo = new THREE.SphereGeometry(0.18, 12, 12);
        const mat = new THREE.MeshStandardMaterial({ color: COLORS.miss });
        mesh = new THREE.Mesh(geo, mat);
        mesh.position.set(x, 0.3, z);
    } else {
        const color = kind === "sunk" ? COLORS.sunk : COLORS.hit;
        const geo = new THREE.CylinderGeometry(0.16, 0.16, 0.6, 12);
        const mat = new THREE.MeshStandardMaterial({
            color, emissive: color, emissiveIntensity: 0.5,
        });
        mesh = new THREE.Mesh(geo, mat);
        mesh.position.set(x, 0.4, z);
    }
    mesh.castShadow = true;
    markerGroup.add(mesh);
}

// ---------------------------------------------------------------------------
// Animation registry (fire-and-forget visual effects, auto-disposed)
// ---------------------------------------------------------------------------
const activeAnims = [];

function spawnAnim(a) {
    a.start = clock.getElapsedTime();
    activeAnims.push(a);
}

function stepAnims() {
    const now = clock.getElapsedTime();
    for (let i = activeAnims.length - 1; i >= 0; i--) {
        const a = activeAnims[i];
        const t01 = Math.min(1, (now - a.start) / a.duration);
        a.update(t01);
        if (t01 >= 1) {
            a.done();
            activeAnims.splice(i, 1);
        }
    }
}

function animSplash(board, r, c) {
    const { x, z } = tileWorldPos(board, r, c);
    const geo = new THREE.RingGeometry(0.1, 0.22, 24);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshBasicMaterial({
        color: COLORS.miss, transparent: true, opacity: 0.9, depthWrite: false,
    });
    const ring = new THREE.Mesh(geo, mat);
    ring.position.set(x, 0.2, z);
    scene.add(ring);
    spawnAnim({
        meshes: [ring], duration: 0.5,
        update(t) {
            const s = 1 + t * 3;
            ring.scale.set(s, s, s);
            mat.opacity = 0.9 * (1 - t);
        },
        done() { scene.remove(ring); geo.dispose(); mat.dispose(); },
    });
}

function animExplosion(board, r, c) {
    const { x, z } = tileWorldPos(board, r, c);
    const meshes = [];
    const dirs = [];
    const flashGeo = new THREE.SphereGeometry(0.2, 12, 12);
    const flashMat = new THREE.MeshBasicMaterial({
        color: 0xffe199, transparent: true, opacity: 0.95,
    });
    const flash = new THREE.Mesh(flashGeo, flashMat);
    flash.position.set(x, 0.5, z);
    scene.add(flash);
    meshes.push(flash);

    const sparkGeo = new THREE.SphereGeometry(0.07, 8, 8);
    const sparks = [];
    for (let i = 0; i < 8; i++) {
        const mat = new THREE.MeshBasicMaterial({
            color: COLORS.hit, transparent: true, opacity: 1,
        });
        const s = new THREE.Mesh(sparkGeo, mat);
        s.position.set(x, 0.5, z);
        const ang = (i / 8) * Math.PI * 2;
        dirs.push(new THREE.Vector3(Math.cos(ang), Math.random() * 1.2 + 0.4,
                                    Math.sin(ang)));
        scene.add(s);
        sparks.push(s);
        meshes.push(s);
    }
    spawnAnim({
        meshes, duration: 0.6,
        update(t) {
            const fs = 1 + t * 4;
            flash.scale.set(fs, fs, fs);
            flashMat.opacity = 0.95 * (1 - t);
            sparks.forEach((s, i) => {
                s.position.set(
                    x + dirs[i].x * t * 1.6,
                    0.5 + dirs[i].y * t * 1.6 - t * t * 1.5,
                    z + dirs[i].z * t * 1.6,
                );
                s.material.opacity = 1 - t;
            });
        },
        done() {
            scene.remove(flash); flashGeo.dispose(); flashMat.dispose();
            sparks.forEach(s => { scene.remove(s); s.material.dispose(); });
            sparkGeo.dispose();
        },
    });
}

// Animate the sinking of the ship group that currently represents `shipName`
// on `board`. This must be called AFTER the render that replaces the ship
// meshes (placeShips disposes the old group), so it animates the live
// replacement mesh rather than one already removed from the scene. The
// replacement sunk mesh is drawn submerged at y=-0.5; lift it back to the
// surface and animate it going under so the sink is actually visible.
function animSink(board, shipName) {
    const mesh = shipMeshes[board].find(m => m.userData.shipName === shipName);
    if (!mesh) return;
    const startY = 0.28;        // water-line resting height from placeShips
    const endY = -0.6;
    mesh.position.y = startY;
    spawnAnim({
        meshes: [mesh], duration: 0.9,
        update(t) {
            mesh.position.y = startY + (endY - startY) * t;
            mesh.rotation.z = t * 0.5;
            mesh.traverse(o => {
                if (o.material) {
                    o.material.transparent = true;
                    o.material.opacity = 1 - t * 0.6;
                }
            });
        },
        done() { mesh.position.y = endY; },   // leave the ship submerged/dark
    });
}

function playResultEffect(board, r, c, result, ship) {
    if (result === "miss") {
        animSplash(board, r, c);
        Sound.playMiss();
    } else if (result === "hit") {
        animExplosion(board, r, c);
        Sound.playHit();
    } else if (result === "sunk") {
        animExplosion(board, r, c);
        Sound.playSunk();
        // The sink animation is NOT started here: the caller re-renders right
        // after this (renderState / renderSpectator), and placeShips disposes
        // and replaces the ship meshes. Starting the sink now would animate a
        // mesh that is about to be removed. Callers instead invoke
        // animSink(board, ship) AFTER their render so it drives the live
        // replacement mesh. See fireAt / fireSalvo / spectateStep.
    }
}

// ---------------------------------------------------------------------------
// Build the world
// ---------------------------------------------------------------------------
const et = buildBoard("enemy");
const pt = buildBoard("player");
enemyTiles.push(...et);
playerTiles.push(...pt);
buildHeatOverlay();
addBoardFrame("enemy");
addBoardFrame("player");

// ---------------------------------------------------------------------------
// Ghost preview (placement) and pending markers (salvo)
// ---------------------------------------------------------------------------
const ghostGroup = new THREE.Group();
scene.add(ghostGroup);

function clearGhost() {
    while (ghostGroup.children.length) {
        const m = ghostGroup.children[0];
        ghostGroup.remove(m);
        if (m.geometry) m.geometry.dispose();
        if (m.material) m.material.dispose();
    }
}

function occupiedPlayerCells() {
    const set = new Set();
    if (state && state.player_ships) {
        state.player_ships.forEach(s => s.cells.forEach(([r, c]) => set.add(`${r},${c}`)));
    }
    return set;
}

function ghostLegal(r, c, size, horizontal) {
    const occ = occupiedPlayerCells();
    for (let i = 0; i < size; i++) {
        const rr = horizontal ? r : r + i;
        const cc = horizontal ? c + i : c;
        if (rr >= GRID || cc >= GRID) return false;
        if (occ.has(`${rr},${cc}`)) return false;
    }
    return true;
}

function showGhost(r, c) {
    clearGhost();
    if (currentShipIndex >= FLEET.length) return;
    const [, size] = FLEET[currentShipIndex];
    const legal = ghostLegal(r, c, size, placeHorizontal);
    const color = legal ? COLORS.ghostOk : COLORS.ghostBad;
    for (let i = 0; i < size; i++) {
        const rr = placeHorizontal ? r : r + i;
        const cc = placeHorizontal ? c + i : c;
        if (rr >= GRID || cc >= GRID) continue;
        const geo = new THREE.BoxGeometry(TILE * 0.8, 0.2, TILE * 0.8);
        const mat = new THREE.MeshBasicMaterial({
            color, transparent: true, opacity: 0.5,
        });
        const m = new THREE.Mesh(geo, mat);
        const { x, z } = tileWorldPos("player", rr, cc);
        m.position.set(x, 0.25, z);
        ghostGroup.add(m);
    }
}

// Pending salvo selection markers on the enemy board.
const pendingGroup = new THREE.Group();
scene.add(pendingGroup);
let pendingCells = [];   // list of {r, c}

function clearPending() {
    pendingCells = [];
    while (pendingGroup.children.length) {
        const m = pendingGroup.children[0];
        pendingGroup.remove(m);
        if (m.geometry) m.geometry.dispose();
        if (m.material) m.material.dispose();
    }
    updateSalvoButton();
}

function togglePending(r, c) {
    const idx = pendingCells.findIndex(p => p.r === r && p.c === c);
    if (idx >= 0) {
        pendingCells.splice(idx, 1);
        // rebuild markers
        while (pendingGroup.children.length) {
            const m = pendingGroup.children[0];
            pendingGroup.remove(m);
            if (m.geometry) m.geometry.dispose();
            if (m.material) m.material.dispose();
        }
        pendingCells.forEach(p => addPendingMarker(p.r, p.c));
    } else {
        if (pendingCells.length >= state.player_salvo_size) return;
        pendingCells.push({ r, c });
        addPendingMarker(r, c);
    }
    updateSalvoButton();
}

function addPendingMarker(r, c) {
    const { x, z } = tileWorldPos("enemy", r, c);
    const geo = new THREE.TorusGeometry(0.3, 0.06, 8, 20);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshBasicMaterial({ color: COLORS.pending });
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x, 0.3, z);
    pendingGroup.add(m);
}

function updateSalvoButton() {
    if (!fireSalvoBtn) return;
    const ready = state && state.mode === "salvo" && state.phase === "battle"
        && pendingCells.length === state.player_salvo_size;
    fireSalvoBtn.disabled = !ready;
}

// ---------------------------------------------------------------------------
// Raycasting
// ---------------------------------------------------------------------------
const raycaster = new THREE.Raycaster();
const mouse = new THREE.Vector2();
let hoverTile = null;

function onPointerMove(event) {
    const rect = renderer.domElement.getBoundingClientRect();
    mouse.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    mouse.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(mouse, camera);

    // Spectator view is non-interactive: never target tiles or show a ghost.
    if (viewMode === "spectate") {
        clearGhost();
        renderer.domElement.style.cursor = "default";
        return;
    }
    if (!state) return;

    if (state.phase === "placement") {
        const hits = raycaster.intersectObjects(playerTiles.flat());
        if (hits.length) {
            const { r, c } = hits[0].object.userData;
            showGhost(r, c);
            renderer.domElement.style.cursor = "crosshair";
        } else {
            clearGhost();
            renderer.domElement.style.cursor = "default";
        }
        return;
    }

    if (state.phase === "battle") {
        const hits = raycaster.intersectObjects(enemyTiles.flat());
        if (hoverTile && !hoverTile.userData.fired) {
            hoverTile.material.opacity = 0.55;
        }
        hoverTile = null;
        if (hits.length && !busy) {
            const tile = hits[0].object;
            if (!tile.userData.fired) {
                tile.material.opacity = 0.85;
                hoverTile = tile;
                renderer.domElement.style.cursor = "crosshair";
                return;
            }
        }
        renderer.domElement.style.cursor = "default";
    }
}

function onClick() {
    // Hard isolation: in spectator view no board click ever touches the
    // Human-vs-AI session (which is nulled out while spectating anyway).
    if (viewMode === "spectate") return;
    if (!state) return;
    Sound.ensureCtx();
    if (state.phase === "placement") {
        raycaster.setFromCamera(mouse, camera);
        const hits = raycaster.intersectObjects(playerTiles.flat());
        if (hits.length) {
            const { r, c } = hits[0].object.userData;
            placeShipAt(r, c);
        }
        return;
    }
    if (state.phase !== "battle" || busy) return;
    if (!hoverTile) return;
    const { r, c } = hoverTile.userData;
    if (state.mode === "salvo") {
        togglePending(r, c);
    } else {
        fireAt(r, c);
    }
}

renderer.domElement.addEventListener("pointermove", onPointerMove);
renderer.domElement.addEventListener("click", onClick);

// ---------------------------------------------------------------------------
// State + DOM
// ---------------------------------------------------------------------------
let state = null;
let viewMode = "human";   // "human" (Human vs AI) | "spectate" (AI vs AI)
let heatmapOn = false;
let currentShipIndex = 0;
let placeHorizontal = true;
let busy = false;
// Human-vs-AI request generation. Bumped on New Game and on entering/leaving
// spectator view. Every human mutation captures this before awaiting and
// applies its response only if the generation and game id still match, so a
// late response can never restore a replaced game or cross into spectator view.
let humanGen = 0;

// Capture the human context for an in-flight request.
function humanContext() {
    return { gen: humanGen, gameId: state ? state.game_id : null };
}

// True if a human response is still valid to apply (same generation, same
// game, still in human view).
function humanStillValid(ctx) {
    return viewMode === "human" && humanGen === ctx.gen
        && state !== null && state.game_id === ctx.gameId;
}

const statusEl = document.getElementById("status");
const enemyHud = document.getElementById("enemy-hud");
const playerHud = document.getElementById("player-hud");
const turnHud = document.getElementById("turn-hud");
const shotLog = document.getElementById("shot-log");
const shipListEl = document.getElementById("ship-list");
const confirmBtn = document.getElementById("confirm");
const fireSalvoBtn = document.getElementById("fire-salvo");
const endScreen = document.getElementById("end-screen");

function setPhaseClass(phase) {
    const salvo = state && state.mode === "salvo" ? " mode-salvo" : "";
    document.body.className = `phase-${phase}${salvo}`;
}

function logLine(side, text) {
    const li = document.createElement("li");
    li.className = side;
    li.textContent = text;
    shotLog.appendChild(li);
    shotLog.scrollTop = shotLog.scrollHeight;
}

// Display the AI's reasoning for its latest shot in the reasoning panel.
// `exp` is the explanation dict from ProbabilityAI.explain_shot.
function showAIReasoning(exp) {
    const body = document.getElementById("ai-reasoning-body");
    if (!body) return;
    const modeLabel = exp.mode === "target"
        ? "TARGET: chasing a damaged ship"
        : "HUNT: searching for ships";
    body.innerHTML =
        `<span class="rzn-mode">${modeLabel}</span>` +
        `<span class="rzn-stat">best cell covered by <b>${exp.cell_count}</b> ` +
        `ship placements (board max ${exp.max_count}, ${exp.tied_cells} tied)</span>` +
        `<span class="rzn-stat">enemy ships afloat: [${exp.remaining.join(", ")}]</span>`;
}

function outcomeText(res) {
    return res.result === "sunk" ? `sunk ${res.ship}` : res.result;
}

const delay = ms => new Promise(r => setTimeout(r, ms));

// ---------------------------------------------------------------------------
// API helper
// ---------------------------------------------------------------------------
async function apiCall(url, opts) {
    const res = await fetch(url, opts);
    let body = null;
    try { body = await res.json(); } catch (e) { body = null; }
    if (!res.ok) {
        const msg = body && body.error ? body.error.message : res.statusText;
        const err = new Error(msg);
        err.code = res.status;
        throw err;
    }
    return body;
}

function post(url, data) {
    return apiCall(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data || {}),
    });
}

// ---------------------------------------------------------------------------
// New game / placement
// ---------------------------------------------------------------------------
async function newGame() {
    stopSpectator();
    viewMode = "human";
    // Invalidate any in-flight human request from a previous game so its
    // late response cannot overwrite this fresh placement state.
    const gen = ++humanGen;
    Sound.playClick();
    const difficulty = document.getElementById("difficulty").value;
    const mode = document.getElementById("mode").value;
    // Set the opponent persona for this game from the chosen difficulty.
    AI_NAME = opponentFor(difficulty).name;
    let fresh;
    try {
        fresh = await post("/api/new", { difficulty, mode });
    } catch (e) {
        statusEl.textContent = `Could not start game: ${e.message}`;
        return;
    }
    // Drop this response if another New Game / spectator entry superseded it.
    if (viewMode !== "human" || humanGen !== gen) return;
    state = fresh;
    currentShipIndex = 0;
    placeHorizontal = true;
    busy = false;
    heatmapOn = false;
    document.getElementById("show-heatmap").checked = false;
    endScreen.classList.add("hidden");
    shotLog.innerHTML = "";
    clearPending();
    clearGhost();
    resetBoards();
    setPhaseClass("placement");
    renderPlacement();
    statusEl.textContent = "Place your fleet (hover a tile, click to drop)";
}

function renderPlacement() {
    placeShips("player", state.player_ships);
    renderShipList();
    confirmBtn.disabled = state.player_ships.length < FLEET.length;
    const remaining = FLEET.length - state.player_ships.length;
    turnHud.textContent = remaining > 0
        ? `Placement: ${remaining} ship(s) left`
        : "All ships placed, confirm to start";
    playerHud.textContent = `Difficulty: ${state.difficulty} | Mode: ${state.mode}`;
    enemyHud.textContent = "Enemy fleet hidden";
}

function renderShipList() {
    shipListEl.innerHTML = "";
    const placedNames = new Set(state.player_ships.map(s => s.name));
    FLEET.forEach(([name, size], i) => {
        const li = document.createElement("li");
        li.textContent = `${name} (${size})`;
        if (placedNames.has(name)) li.classList.add("placed");
        else if (i === currentShipIndex) li.classList.add("current");
        shipListEl.appendChild(li);
    });
}

async function placeShipAt(r, c) {
    if (currentShipIndex >= FLEET.length) return;
    const [name] = FLEET[currentShipIndex];
    const ctx = humanContext();
    let next;
    try {
        next = await post("/api/place", {
            game_id: ctx.gameId, ship: name,
            row: r, col: c, horizontal: placeHorizontal,
        });
    } catch (e) {
        if (humanStillValid(ctx)) statusEl.textContent = `Cannot place there: ${e.message}`;
        return;
    }
    if (!humanStillValid(ctx)) return;
    state = next;
    Sound.playClick();
    clearGhost();
    // advance to the next unplaced ship
    const placed = new Set(state.player_ships.map(s => s.name));
    currentShipIndex = FLEET.findIndex(([n]) => !placed.has(n));
    if (currentShipIndex === -1) currentShipIndex = FLEET.length;
    renderPlacement();
}

async function autoPlace() {
    Sound.playClick();
    const ctx = humanContext();
    let next;
    try {
        next = await post("/api/autoplace", { game_id: ctx.gameId });
    } catch (e) {
        if (humanStillValid(ctx)) statusEl.textContent = e.message;
        return;
    }
    if (!humanStillValid(ctx)) return;
    state = next;
    currentShipIndex = FLEET.length;
    clearGhost();
    renderPlacement();
    statusEl.textContent = "Fleet placed, confirm to start";
}

async function confirmPlacement() {
    Sound.playClick();
    const ctx = humanContext();
    let next;
    try {
        next = await post("/api/confirm", { game_id: ctx.gameId });
    } catch (e) {
        if (humanStillValid(ctx)) statusEl.textContent = e.message;
        return;
    }
    if (!humanStillValid(ctx)) return;
    state = next;
    clearGhost();
    setPhaseClass("battle");
    renderState(state);
    updateSalvoButton();
    if (state.mode === "salvo") {
        statusEl.textContent = "Salvo: pick your shots and fire";
    } else {
        statusEl.textContent = "Your turn (click an enemy tile to fire)";
    }
    turnHud.textContent = battleTurnText();
}

function battleTurnText() {
    if (state.mode === "salvo") {
        // player_salvo_size is the required shot count for this turn (it is
        // capped by remaining untried enemy cells late in the game). The
        // surviving-fleet count is a separate quantity derived from the
        // player's own ships, so it is reported from player_ships, not the
        // (possibly cell-capped) quota, to avoid under-reporting the fleet.
        const afloat = (state.player_ships || []).filter(s => !s.sunk).length;
        return `Salvo: pick ${state.player_salvo_size} shot(s) ` +
               `(${afloat} afloat) | shots: ${playerShotCount()}`;
    }
    return `Your move  |  shots fired: ${playerShotCount()}`;
}

// Count the player's shots so far (marks on the enemy board).
function playerShotCount() {
    if (!state || !state.ai_board) return 0;
    let n = 0;
    for (const row of state.ai_board) {
        for (const cell of row) {
            if (cell === "X" || cell === "o" || cell === "#") n++;
        }
    }
    return n;
}

function rotate() {
    Sound.playClick();
    placeHorizontal = !placeHorizontal;
    document.getElementById("rotate").textContent =
        `Orientation: ${placeHorizontal ? "Horizontal" : "Vertical"}`;
}

// ---------------------------------------------------------------------------
// Classic battle
// ---------------------------------------------------------------------------
async function fireAt(r, c) {
    busy = true;
    const ctx = humanContext();
    Sound.playFire();
    let next;
    try {
        next = await post("/api/fire", { game_id: ctx.gameId, row: r, col: c });
    } catch (e) {
        busy = false;
        if (!humanStillValid(ctx)) return;
        if (e.code === 404) {
            statusEl.textContent = "This game expired. Start a new game.";
        } else {
            statusEl.textContent = e.message;
            logLine("you", `You -> (${r},${c}): ${e.message}`);
        }
        return;
    }
    // A New Game or spectator entry during the shot supersedes this response.
    if (!humanStillValid(ctx)) { busy = false; return; }
    // Snapshot the player board as it was BEFORE this turn so the AI's reply
    // is not painted before its fire cue plays.
    const prevPlayerBoard = state ? state.player_board : null;
    const prevPlayerShips = state ? state.player_ships : null;
    state = next;

    enemyTiles[r][c].userData.fired = true;
    const pr = state.player_result;
    logLine("you", `You -> (${r},${c}): ${outcomeText(pr)}`);
    playResultEffect("enemy", r, c, pr.result, pr.ship);
    // Stage: enemy board updates now; player board stays at the pre-AI
    // snapshot until the AI cue below.
    renderPlayerShot(state, prevPlayerBoard, prevPlayerShips);

    if (state.ai_move) {
        turnHud.textContent = `${AI_NAME} is thinking...`;
        turnHud.classList.add("thinking");       // pulsing banner cue
        if (heatmapOn) refreshHeatmap();          // show the belief it's using
        await delay(600);
        turnHud.classList.remove("thinking");
        // If the game was replaced during the pause, stop touching the scene.
        if (!humanStillValid(ctx)) { busy = false; return; }
        const am = state.ai_move;
        Sound.playFire();
        logLine("ai", `${AI_NAME} -> (${am.row},${am.col}): ${outcomeText(am)}`);
        // Show the AI's reasoning for this shot (Hard / probability AI only).
        if (am.explanation) showAIReasoning(am.explanation);
        playResultEffect("player", am.row, am.col, am.result, am.ship);
        // Now reveal the AI's shot on the player board.
        renderState(state);
        // Sink animation runs AFTER the render so it drives the live
        // replacement ship mesh (placeShips disposed the previous one).
        if (am.result === "sunk" && am.ship) {
            animSink("player", am.ship);
            statusEl.textContent = sinkTaunt(am.ship);   // opponent taunt
        }
    }

    busy = false;
    if (!humanStillValid(ctx)) return;
    if (state.phase === "over") { showEndScreen(); return; }
    turnHud.textContent = "Your move";
    if (heatmapOn) refreshHeatmap();
}

// ---------------------------------------------------------------------------
// Salvo battle
// ---------------------------------------------------------------------------
async function fireSalvo() {
    if (!state || busy) return;
    if (pendingCells.length !== state.player_salvo_size) return;
    busy = true;
    const ctx = humanContext();
    const cells = pendingCells.map(p => ({ row: p.r, col: p.c }));
    let next;
    try {
        next = await post("/api/salvo", { game_id: ctx.gameId, cells });
    } catch (e) {
        busy = false;
        if (humanStillValid(ctx)) statusEl.textContent = e.message;
        return;
    }
    if (!humanStillValid(ctx)) { busy = false; return; }
    // Snapshot the player board before the AI batch so the AI's shots are not
    // painted before their fire cues below.
    const prevPlayerBoard = state ? state.player_board : null;
    const prevPlayerShips = state ? state.player_ships : null;
    state = next;
    clearPending();

    for (const res of state.player_salvo.results) {
        if (!humanStillValid(ctx)) { busy = false; return; }
        enemyTiles[res.row][res.col].userData.fired = true;
        Sound.playFire();
        logLine("you", `You -> (${res.row},${res.col}): ${outcomeText(res)}`);
        playResultEffect("enemy", res.row, res.col, res.result, res.ship);
        await delay(180);
    }
    if (!humanStillValid(ctx)) { busy = false; return; }
    // Stage: enemy board reflects the player's volley; player board stays at
    // the pre-AI snapshot until each AI cue lands below.
    renderPlayerShot(state, prevPlayerBoard, prevPlayerShips);

    if (state.ai_salvo) {
        turnHud.textContent = `${AI_NAME} is firing...`;
        await delay(500);
        for (const res of state.ai_salvo.results) {
            if (!humanStillValid(ctx)) { busy = false; return; }
            Sound.playFire();
            logLine("ai", `${AI_NAME} -> (${res.row},${res.col}): ${outcomeText(res)}`);
            playResultEffect("player", res.row, res.col, res.result, res.ship);
            await delay(180);
        }
        if (!humanStillValid(ctx)) { busy = false; return; }
        // Reveal the full AI volley on the player board now.
        renderState(state);
        // Sink animations run AFTER the render on the live replacement meshes.
        for (const res of state.ai_salvo.results) {
            if (res.result === "sunk" && res.ship) animSink("player", res.ship);
        }
    }

    busy = false;
    if (!humanStillValid(ctx)) return;
    if (state.phase === "over") { showEndScreen(); return; }
    turnHud.textContent = battleTurnText();
    updateSalvoButton();
    if (heatmapOn) refreshHeatmap();
}

// ---------------------------------------------------------------------------
// Heatmap
// ---------------------------------------------------------------------------
async function refreshHeatmap() {
    if (!state || !state.heatmap_available) return;
    // Capture the human context so a delayed response cannot repaint the
    // overlay after a New Game, after entering spectator view, or over a
    // different game's map.
    const ctx = humanContext();
    let data;
    try { data = await apiCall(`/api/heatmap/${ctx.gameId}`); }
    catch (e) { return; }
    // Drop the response if the view, generation, or game changed while the
    // request was in flight, or if the toggle was switched off meanwhile.
    if (!humanStillValid(ctx) || !heatmapOn) return;
    const norm = data.normalized;
    for (let r = 0; r < GRID; r++) {
        for (let c = 0; c < GRID; c++) {
            const v = norm[r][c];
            const tile = playerHeatTiles[r][c];
            tile.material.opacity = heatmapOn ? v * 0.75 : 0.0;
            const color = new THREE.Color();
            color.setHSL((1 - v) * 0.6, 0.9, 0.5);
            tile.material.color = color;
        }
    }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------
function resetBoards() {
    clearMarkers();
    // Dispose BOTH boards' ship meshes. Clearing only the enemy board left the
    // player's fleet visible when switching into the AI-vs-AI spectator view.
    ["enemy", "player"].forEach(board => {
        shipMeshes[board].forEach(m => { scene.remove(m); disposeGroup(m); });
        shipMeshes[board].length = 0;
    });
    enemyTiles.flat().forEach(t => {
        t.userData.fired = false;
        t.material.color.setHex(COLORS.enemyTile);
        t.material.opacity = 0.55;
    });
    playerTiles.flat().forEach(t => {
        t.material.color.setHex(COLORS.playerTile);
        t.material.opacity = 0.55;
    });
    playerHeatTiles.flat().forEach(t => (t.material.opacity = 0.0));
}

// Draw markers for one board code grid onto the given board origin.
function drawBoardMarkers(board, grid) {
    for (let r = 0; r < GRID; r++) {
        for (let c = 0; c < GRID; c++) {
            const code = grid[r][c];
            if (code === "X") addMarker(board, r, c, "hit");
            else if (code === "o") addMarker(board, r, c, "miss");
            else if (code === "#") addMarker(board, r, c, "sunk");
        }
    }
}

// `playerShips` lets a staged render pass the PRE-AI fleet so the "Your fleet"
// count stays frozen with the player board until the AI fire cue plays; it
// defaults to the current response's ships for full renders.
function renderHuds(s, playerShips) {
    const enemyHitCount = s.ai_board.flat().filter(x => x === "X" || x === "#").length;
    enemyHud.textContent = `Enemy hits taken: ${enemyHitCount}`;
    const ships = playerShips || s.player_ships;
    playerHud.textContent =
        `Your fleet: ${ships.filter(sh => !sh.sunk).length} / ${ships.length} afloat`;
}

// Full render: both boards. Used when there is no staged AI cue to wait for
// (placement/confirm, end of turn).
function renderState(s) {
    clearMarkers();
    drawBoardMarkers("enemy", s.ai_board);
    placeShips("player", s.player_ships);
    drawBoardMarkers("player", s.player_board);
    renderHuds(s);
}

// Staged render: show the player's shots on the enemy board now, but keep the
// player's own board frozen at `prevPlayerBoard`/`prevPlayerShips` so the AI's
// reply is not revealed before its fire cue. A full renderState(s) follows the
// AI cue. If no previous snapshot exists (first shot), fall back to the empty
// player board, which is still correct (no AI shot has landed yet).
function renderPlayerShot(s, prevPlayerBoard, prevPlayerShips) {
    clearMarkers();
    drawBoardMarkers("enemy", s.ai_board);
    const frozenShips = prevPlayerShips || s.player_ships;
    placeShips("player", frozenShips);
    if (prevPlayerBoard) drawBoardMarkers("player", prevPlayerBoard);
    // Keep the player fleet HUD frozen with the board; the AI's sink (if any)
    // is disclosed only when the full renderState(s) runs after the AI cue.
    renderHuds(s, frozenShips);
}

function showEndScreen() {
    const s = state.stats;
    const won = state.winner === "player";
    document.getElementById("end-title").textContent =
        won ? `Victory! You sank ${AI_NAME}'s fleet.`
            : `Defeat. ${AI_NAME} won.`;
    document.getElementById("p-shots").textContent = s.player.shots;
    document.getElementById("a-shots").textContent = s.ai.shots;
    document.getElementById("p-hits").textContent = s.player.hits;
    document.getElementById("a-hits").textContent = s.ai.hits;
    document.getElementById("p-misses").textContent = s.player.misses;
    document.getElementById("a-misses").textContent = s.ai.misses;
    document.getElementById("p-acc").textContent = `${s.player.accuracy}%`;
    document.getElementById("a-acc").textContent = `${s.ai.accuracy}%`;

    // Persistent win/loss record across games (localStorage).
    const rec = recordResult(won);
    const recEl = document.getElementById("record-line");
    if (recEl) {
        recEl.textContent =
            `Your record vs the fleet: ${rec.wins}W - ${rec.losses}L ` +
            `(${rec.games} game${rec.games === 1 ? "" : "s"})`;
    }

    setPhaseClass("over");
    endScreen.classList.remove("hidden");
    turnHud.textContent = "Game over";
    if (won) Sound.playWin(); else Sound.playLose();
}

// Persist a win/loss tally in localStorage so a returning player sees their
// record. Falls back to an in-memory object if storage is unavailable.
let memRecord = { wins: 0, losses: 0, games: 0 };
function recordResult(won) {
    let rec = memRecord;
    try {
        rec = JSON.parse(localStorage.getItem("bs_record")) || memRecord;
    } catch (e) { rec = memRecord; }
    if (won) rec.wins = (rec.wins || 0) + 1;
    else rec.losses = (rec.losses || 0) + 1;
    rec.games = (rec.games || 0) + 1;
    try { localStorage.setItem("bs_record", JSON.stringify(rec)); } catch (e) {}
    memRecord = rec;
    return rec;
}

// ---------------------------------------------------------------------------
// Spectator (AI vs AI)
// ---------------------------------------------------------------------------
let spectator = null;        // latest spectator state
let spectateRunning = false; // auto-play loop active (scheduling flag only)
// Single-flight gate OWNED by a specific operation. `spectateOpId` is non-null
// while a create/step fetch is outstanding and holds the id of that operation;
// only the operation whose id still matches may clear the gate on settle. A
// stale completion that no longer owns the gate (because Exit replaced it, or a
// generation bumped past it) leaves the gate as-is, so it can never release a
// newer request's reservation. `spectateOpSeq` hands out monotonic ids.
let spectateOpId = null;
let spectateOpSeq = 0;
// Session generation: bumped only when the spectator session is replaced or
// the view is exited. A step response is applied as long as its session is
// still current, even if Pause has stopped scheduling. Pause must NOT discard
// a turn the server already committed (that would skip a recorded shot).
let spectateSessionGen = 0;
// Start-intent generation: bumped by Pause, Step, Exit, and new-session Start.
// A Start that is awaiting session creation captures the intent generation it
// began with; if Pause (or any other intent change) fires during that await,
// the generation moves and the resumed Start must NOT begin auto-play. This is
// tracked independently of spectateRunning so a Pause during startup is not
// lost just because the loop had not begun scheduling yet.
let spectateIntentGen = 0;

// Try to reserve the single-flight gate. Returns an operation id on success,
// or null if a create/step is already outstanding.
function acquireSpectateGate() {
    if (spectateOpId !== null) return null;
    spectateOpId = ++spectateOpSeq;
    return spectateOpId;
}

// Release the gate only if `opId` still owns it. A stale completion whose
// ownership was revoked (Exit/replacement) is a no-op here.
function releaseSpectateGate(opId) {
    if (spectateOpId === opId) spectateOpId = null;
}

function enterSpectator() {
    stopSpectator();
    viewMode = "spectate";
    // Invalidate any in-flight Human-vs-AI request so a late response cannot
    // restore the human game or switch the page back to battle while watching.
    humanGen++;
    // Null the Human-vs-AI session so no stale click/hover can reach it and
    // so renderState() cannot fight the spectator render.
    state = null;
    hoverTile = null;
    busy = false;
    clearGhost();
    clearPending();
    Sound.playClick();
    setPhaseClass("spectate");
    endScreen.classList.add("hidden");
    shotLog.innerHTML = "";
    resetBoards();
    statusEl.textContent = "AI vs AI: press Start";
    // (spectator sides are generic AIs, not the named human opponent)
    turnHud.textContent = "Ready";
}

function stopSpectator() {
    spectateRunning = false;
    spectateSessionGen++;      // this session is gone: drop its late responses
    spectateIntentGen++;       // cancel any pending Start intent
    // Revoke ownership of the gate WITHOUT pretending the in-flight fetch has
    // finished. Any outstanding request still runs, but its settle will no
    // longer own spectateOpId, so it cannot render stale state and cannot
    // release a reservation taken by a newer operation. Reset the gate to free
    // so the next operation (e.g. a fresh match) can reserve it immediately.
    spectateOpId = null;
    spectator = null;
}

// Create a fresh AI-vs-AI session. Returns true only if the response was
// applied (still in spectator view, same session generation, no newer
// creation/step in flight). Shares the owned single-flight gate with
// spectateStep so a creation and a step can never overlap and rapid Start/Step
// cannot spawn multiple orphan sessions.
async function spectateNew() {
    const opId = acquireSpectateGate();
    if (opId === null) return false;        // single-flight across create+step
    const diffA = document.getElementById("diff-a").value;
    const diffB = document.getElementById("diff-b").value;
    // Starting a new match replaces the session; invalidate the old one and
    // capture the generation this creation belongs to.
    spectateSessionGen++;
    const gen = spectateSessionGen;
    let fresh;
    try {
        fresh = await post("/api/spectate/new",
            { diff_a: diffA, diff_b: diffB });
    } catch (e) {
        releaseSpectateGate(opId);
        if (viewMode === "spectate" && gen === spectateSessionGen) {
            spectateRunning = false;
            statusEl.textContent = `Could not start match: ${e.message}`;
        }
        return false;
    }
    releaseSpectateGate(opId);
    // Drop the response if the view was exited or the session was replaced
    // while the request was in flight, so a pending creation can never
    // repaint the human view or start a background loop on a stale session.
    if (viewMode !== "spectate" || gen !== spectateSessionGen) return false;
    spectator = fresh;
    renderSpectator(spectator);
    statusEl.textContent = `Side A (${diffA}) vs Side B (${diffB})`;
    return true;
}

// Advance exactly one spectator turn. Returns true if the game is still live.
// A response is applied as long as its SESSION is still current (same
// generation); Pause does not bump the session generation, so a turn the
// server already committed is never thrown away. `gen` identifies the session
// this call belongs to.
async function spectateStep(gen) {
    if (!spectator || spectator.winner) return false;
    const opId = acquireSpectateGate();
    if (opId === null) return false;         // single-flight: one step at a time
    const gameId = spectator.game_id;
    let next;
    try {
        next = await post("/api/spectate/step", { game_id: gameId });
    } catch (e) {
        releaseSpectateGate(opId);
        if (gen === spectateSessionGen) {
            spectateRunning = false;
            statusEl.textContent = e.message;
        }
        return false;
    }
    releaseSpectateGate(opId);
    // Drop only if the whole session was replaced/exited meanwhile. The server
    // already committed this shot, so if the session still matches we must
    // apply it (even if Pause stopped the auto-loop).
    if (gen !== spectateSessionGen) return false;
    spectator = next;
    const m = spectator.last_move;
    const side = spectator.last_side;
    const board = side === "A" ? "enemy" : "player";   // A fires at board B
    logLine(side === "A" ? "you" : "ai",
        `${side} -> (${m.row},${m.col}): ${outcomeText(m)}`);
    playResultEffect(board, m.row, m.col, m.result, m.ship);
    renderSpectator(spectator);
    // Sink animation runs AFTER renderSpectator (which replaced the ship
    // meshes) so it drives the live mesh on whichever board was hit. Both
    // fleets are revealed in spectator view, so either side's ship submerges.
    if (m.result === "sunk" && m.ship) animSink(board, m.ship);
    if (spectator.winner) {
        spectateRunning = false;
        statusEl.textContent = spectator.winner_label;
        turnHud.textContent = spectator.winner_label;
        if (spectator.winner_label === "A wins") Sound.playWin();
        else Sound.playLose();
        return false;
    }
    return true;
}

function renderSpectator(s) {
    clearMarkers();
    // Side A -> player origin, side B -> enemy origin.
    placeShips("player", s.ships_a);
    placeShips("enemy", s.ships_b);
    for (let r = 0; r < GRID; r++) {
        for (let c = 0; c < GRID; c++) {
            const a = s.board_a[r][c];
            if (a === "X") addMarker("player", r, c, "hit");
            else if (a === "o") addMarker("player", r, c, "miss");
            else if (a === "#") addMarker("player", r, c, "sunk");
            const b = s.board_b[r][c];
            if (b === "X") addMarker("enemy", r, c, "hit");
            else if (b === "o") addMarker("enemy", r, c, "miss");
            else if (b === "#") addMarker("enemy", r, c, "sunk");
        }
    }
    const aAfloat = s.ships_a.filter(x => !x.sunk).length;
    const bAfloat = s.ships_b.filter(x => !x.sunk).length;
    playerHud.textContent = `Side A (${s.diff_a}): ${aAfloat} afloat`;
    enemyHud.textContent = `Side B (${s.diff_b}): ${bAfloat} afloat`;
    if (!s.winner) turnHud.textContent = `Next: side ${s.turn}`;
}

async function spectateStart() {
    Sound.ensureCtx();
    Sound.playClick();
    if (spectateRunning) return;          // already auto-playing
    // Record the intent to run as of this click. Pause/Step/Exit bump
    // spectateIntentGen; if any of those fires while we await session
    // creation below, `intent` goes stale and we must not begin auto-play.
    const intent = ++spectateIntentGen;
    if (!spectator || spectator.winner) {
        shotLog.innerHTML = "";
        const created = await spectateNew();
        // Creation may have been superseded (Exit/new match) or failed; only
        // start the loop if we now hold a live, unfinished session AND the
        // Start intent was not cancelled (e.g. by a Pause) during creation.
        if (!created || viewMode !== "spectate"
            || !spectator || spectator.winner
            || intent !== spectateIntentGen) {
            return;
        }
    } else if (intent !== spectateIntentGen) {
        return;
    }
    // Single-flight awaited loop (via spectateStep's gate): at most one
    // /api/spectate/step is in flight at a time, so steps never overlap or
    // render out of order. The loop stops scheduling as soon as Pause clears
    // spectateRunning, but an already-committed step still applies.
    spectateRunning = true;
    const gen = spectateSessionGen;
    while (spectateRunning && gen === spectateSessionGen) {
        const alive = await spectateStep(gen);
        if (!alive || !spectateRunning || gen !== spectateSessionGen) break;
        // Read the speed slider per step so live speed changes take effect.
        const speed = parseInt(
            document.getElementById("spectate-speed").value, 10);
        await delay(speed);
    }
}

function spectatePause() {
    Sound.playClick();
    // Stop scheduling further turns. Do NOT bump the session generation: a
    // step whose response is already in flight was committed on the server
    // and must still be applied so the shot log stays in sync. DO bump the
    // intent generation so a Start that is still awaiting session creation
    // cancels its pending auto-play instead of resuming it after the await.
    spectateRunning = false;
    spectateIntentGen++;
}

async function spectateSingleStep() {
    Sound.ensureCtx();
    Sound.playClick();
    spectateRunning = false;              // stop auto-play (keep the session)
    spectateIntentGen++;                  // cancel any pending Start intent
    if (!spectator || spectator.winner) {
        const created = await spectateNew();
        if (!created || viewMode !== "spectate") return;
    }
    await spectateStep(spectateSessionGen);
}

function exitSpectator() {
    stopSpectator();
    newGame();                            // sets viewMode back to "human"
}

// ---------------------------------------------------------------------------
// Controls wiring
// ---------------------------------------------------------------------------
document.getElementById("new-game").addEventListener("click", newGame);
document.getElementById("rotate").addEventListener("click", rotate);
document.getElementById("auto-place").addEventListener("click", autoPlace);
confirmBtn.addEventListener("click", confirmPlacement);
fireSalvoBtn.addEventListener("click", fireSalvo);
document.getElementById("play-again").addEventListener("click", newGame);

document.getElementById("spectate-btn").addEventListener("click", enterSpectator);
document.getElementById("spectate-start").addEventListener("click", spectateStart);
document.getElementById("spectate-pause").addEventListener("click", spectatePause);
document.getElementById("spectate-step").addEventListener("click", spectateSingleStep);
document.getElementById("spectate-exit").addEventListener("click", exitSpectator);

document.getElementById("show-heatmap").addEventListener("change", (e) => {
    heatmapOn = e.target.checked;
    if (heatmapOn) refreshHeatmap();
    else playerHeatTiles.flat().forEach(t => (t.material.opacity = 0.0));
});

const muteBox = document.getElementById("mute");
muteBox.checked = Sound.isMuted();
muteBox.addEventListener("change", () => {
    Sound.ensureCtx();
    Sound.setMuted(muteBox.checked);
});

// Unlock audio on the first user gesture (autoplay policy).
document.addEventListener("click", () => Sound.ensureCtx(), { once: true });

// ---------------------------------------------------------------------------
// Resize + render loop
// ---------------------------------------------------------------------------
window.addEventListener("resize", () => {
    camera.aspect = container.clientWidth / container.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(container.clientWidth, container.clientHeight);
});

// Intro camera sweep: a short cinematic orbit on first load that eases into
// the default play view. Disabled once it completes (or on first user input)
// so it never fights the OrbitControls.
const INTRO_DURATION = 2.6;               // seconds
let introActive = true;
const introStart = { x: -26, y: 30, z: 6 };
const introEnd = { x: 0, y: 20, z: 24 };

function cancelIntro() {
    introActive = false;
    controls.enabled = true;
}
// Any interaction skips the intro immediately.
renderer.domElement.addEventListener("pointerdown", cancelIntro, { once: true });

controls.enabled = false;                 // locked during the intro
camera.position.set(introStart.x, introStart.y, introStart.z);

function updateIntro(t) {
    const p = Math.min(t / INTRO_DURATION, 1);
    // ease-in-out cubic
    const e = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
    camera.position.set(
        introStart.x + (introEnd.x - introStart.x) * e,
        introStart.y + (introEnd.y - introStart.y) * e,
        introStart.z + (introEnd.z - introStart.z) * e,
    );
    camera.lookAt(0, 0, 0);
    if (p >= 1) cancelIntro();
}

const clock = new THREE.Clock();
function animate() {
    requestAnimationFrame(animate);
    const t = clock.getElapsedTime();
    animateOcean(t);
    stepAnims();
    if (introActive) {
        updateIntro(t);
    } else {
        controls.update();
    }
    renderer.render(scene, camera);
}
animate();

// Start in placement for a fresh Human-vs-AI game.
newGame();
