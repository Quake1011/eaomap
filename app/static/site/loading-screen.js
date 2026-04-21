const STEP_TITLES = {
  bundle: "Готовим карту",
  map: "Поднимаем слои",
  objects: "Загружаем объекты",
  ui: "Собираем интерфейс",
};

const refs = {
  overlay: document.getElementById("app-loading-overlay"),
  scene: document.getElementById("app-loading-visual"),
  canvas: document.getElementById("app-loading-canvas"),
  title: document.getElementById("app-loading-title"),
};

const state = {
  title: refs.title?.textContent?.trim() || "Загружаем карту",
  stepId: "bundle",
  isError: false,
  initialized: false,
  running: false,
  rafId: 0,
  width: 0,
  height: 0,
  dpr: 1,
  cols: 0,
  rows: 0,
  field: new Float32Array(0),
  balls: [],
  tempCanvas: null,
  tempCtx: null,
  ctx: null,
  cursor: {
    active: false,
    engaged: false,
    x: 0,
    y: 0,
    prevX: 0,
    prevY: 0,
    radius: 44,
    bladeRadius: 92,
  },
};

const BALL_COUNT = 10;
const GRID_STEP = 10;
const ISO = 1;
const MAX_BALL_SPEED = 2.9;

function rand(min, max) {
  return Math.random() * (max - min) + min;
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function randomHue() {
  return Math.floor(Math.random() * 360);
}

function normalizeAngleDelta(angle) {
  return Math.atan2(Math.sin(angle), Math.cos(angle));
}

function limitBallSpeed(ball, maxSpeed = MAX_BALL_SPEED) {
  const speed = Math.hypot(ball.vx, ball.vy);
  if (speed <= maxSpeed || speed <= 0.0001) {
    return;
  }
  const scale = maxSpeed / speed;
  ball.vx *= scale;
  ball.vy *= scale;
}

function getPointerPosition(event) {
  if (!refs.scene) {
    return null;
  }
  const rect = refs.scene.getBoundingClientRect();
  return {
    x: event.clientX - rect.left,
    y: event.clientY - rect.top,
  };
}

function setCursorPosition(position) {
  if (!position) {
    return;
  }
  const cursor = state.cursor;
  cursor.x = clamp(position.x, 0, state.width);
  cursor.y = clamp(position.y, 0, state.height);
  if (!cursor.engaged) {
    cursor.prevX = cursor.x;
    cursor.prevY = cursor.y;
    cursor.engaged = true;
  }
}

function handlePointerMove(event) {
  state.cursor.active = true;
  setCursorPosition(getPointerPosition(event));
}

function handlePointerEnter(event) {
  state.cursor.active = true;
  state.cursor.engaged = false;
  setCursorPosition(getPointerPosition(event));
}

function handlePointerLeave() {
  state.cursor.active = false;
  state.cursor.engaged = false;
}

function getClosestPointOnSegment(px, py, ax, ay, bx, by) {
  const abx = bx - ax;
  const aby = by - ay;
  const lengthSq = (abx * abx) + (aby * aby);
  if (lengthSq <= 0.0001) {
    return { x: ax, y: ay, t: 0 };
  }
  const t = clamp((((px - ax) * abx) + ((py - ay) * aby)) / lengthSq, 0, 1);
  return {
    x: ax + (abx * t),
    y: ay + (aby * t),
    t,
  };
}

function resize() {
  if (!refs.scene || !refs.canvas || !state.ctx) {
    return;
  }
  const rect = refs.scene.getBoundingClientRect();
  state.width = rect.width;
  state.height = rect.height;
  state.dpr = Math.min(window.devicePixelRatio || 1, 1.35);

  refs.canvas.width = Math.floor(state.width * state.dpr);
  refs.canvas.height = Math.floor(state.height * state.dpr);
  state.ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);

  state.tempCanvas = document.createElement("canvas");
  state.tempCanvas.width = Math.floor(state.width);
  state.tempCanvas.height = Math.floor(state.height);
  state.tempCtx = state.tempCanvas.getContext("2d", { alpha: true });

  state.cols = Math.ceil(state.width / GRID_STEP) + 1;
  state.rows = Math.ceil(state.height / GRID_STEP) + 1;
  state.field = new Float32Array(state.cols * state.rows);
}

function createBall(existing) {
  const radius = rand(44, 62);
  const vx = rand(-2.1, 2.1) || 1.3;
  const vy = rand(-2.1, 2.1) || -1.4;
  const initialAngle = Math.atan2(vy, vx);
  let x = 0;
  let y = 0;
  let tries = 0;
  let ok = false;

  while (!ok && tries < 500) {
    x = rand(radius + 20, state.width - radius - 20);
    y = rand(radius + 20, state.height - radius - 20);
    ok = true;
    for (const ball of existing) {
      const dx = x - ball.x;
      const dy = y - ball.y;
      if (Math.hypot(dx, dy) < radius + ball.radius + 20) {
        ok = false;
        break;
      }
    }
    tries += 1;
  }

  return {
    x,
    y,
    vx,
    vy,
    radius,
    baseRadius: radius,
    mass: radius * radius * 0.02,
    hue: randomHue(),
    flash: 0,
    squashX: 1,
    squashY: 1,
    stretch: 0,
    stretchVelocity: 0,
    angle: initialAngle,
    targetAngle: initialAngle,
    trailX: x,
    trailY: y,
  };
}

function initScene() {
  resize();
  state.balls.length = 0;
  for (let index = 0; index < BALL_COUNT; index += 1) {
    state.balls.push(createBall(state.balls));
  }
}

function recolor(ball) {
  ball.hue = randomHue();
  ball.flash = 1;
}

function applyDeform(ball, nx, ny, strength) {
  const amount = clamp(strength * 0.02, 0, 0.32);
  const impactAngle = Math.atan2(ny, nx);
  ball.targetAngle += normalizeAngleDelta(impactAngle - ball.targetAngle) * 0.72;
  ball.stretchVelocity += amount * 0.16;
  ball.flash = Math.max(ball.flash, amount * 2.2);
}

function applyCursorDeform(ball, nx, ny, strength) {
  const amount = clamp(strength * 0.008, 0, 0.08);
  const impactAngle = Math.atan2(ny, nx);
  ball.targetAngle += normalizeAngleDelta(impactAngle - ball.targetAngle) * 0.28;
  ball.stretchVelocity += amount * 0.03;
  ball.flash = Math.max(ball.flash, amount * 1.6);
}

function collideWalls(ball) {
  let hit = false;
  let nx = 0;
  let ny = 0;

  if (ball.x - ball.radius < 0) {
    ball.x = ball.radius;
    ball.vx *= -1;
    hit = true;
    nx = 1;
  } else if (ball.x + ball.radius > state.width) {
    ball.x = state.width - ball.radius;
    ball.vx *= -1;
    hit = true;
    nx = -1;
  }

  if (ball.y - ball.radius < 0) {
    ball.y = ball.radius;
    ball.vy *= -1;
    hit = true;
    ny = 1;
  } else if (ball.y + ball.radius > state.height) {
    ball.y = state.height - ball.radius;
    ball.vy *= -1;
    hit = true;
    ny = -1;
  }

  if (hit) {
    const speed = Math.hypot(ball.vx, ball.vy);
    applyDeform(ball, nx, ny, speed);
    recolor(ball);
  }
}

function resolveCollision(a, b) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  let distance = Math.hypot(dx, dy);
  if (distance === 0) {
    distance = 0.0001;
  }

  const nx = dx / distance;
  const ny = dy / distance;
  const minDistance = a.radius + b.radius;

  if (distance < minDistance) {
    const overlap = minDistance - distance;
    const totalMass = a.mass + b.mass;
    const aMove = overlap * (b.mass / totalMass);
    const bMove = overlap * (a.mass / totalMass);

    a.x -= nx * aMove;
    a.y -= ny * aMove;
    b.x += nx * bMove;
    b.y += ny * bMove;
  }

  const rvx = b.vx - a.vx;
  const rvy = b.vy - a.vy;
  const velocityAlongNormal = (rvx * nx) + (rvy * ny);

  if (distance < minDistance && velocityAlongNormal < 0) {
    const restitution = 0.985;
    const impulse = (-(1 + restitution) * velocityAlongNormal) / ((1 / a.mass) + (1 / b.mass));
    const ix = impulse * nx;
    const iy = impulse * ny;

    a.vx -= ix / a.mass;
    a.vy -= iy / a.mass;
    b.vx += ix / b.mass;
    b.vy += iy / b.mass;

    const impact = Math.abs(velocityAlongNormal);
    applyDeform(a, nx, ny, impact);
    applyDeform(b, -nx, -ny, impact);
    recolor(a);
    recolor(b);
  }
}

function updateSquash(ball) {
  const spring = 0.15;
  const damping = 0.84;
  const rotateCatchup = 0.1;
  const driftCatchup = 0.055;

  ball.stretchVelocity += (0 - ball.stretch) * spring;
  ball.stretchVelocity *= damping;
  ball.stretch += ball.stretchVelocity;
  ball.stretch = clamp(ball.stretch, -0.03, 0.09);

  const majorAxis = clamp(1 + ball.stretch, 0.94, 1.09);
  const minorAxis = clamp(1 / majorAxis, 0.94, 1.06);
  ball.squashX += (majorAxis - ball.squashX) * 0.34;
  ball.squashY += (minorAxis - ball.squashY) * 0.34;

  ball.flash *= 0.92;
  if (ball.flash < 0.01) {
    ball.flash = 0;
  }

  const speed = Math.hypot(ball.vx, ball.vy);
  if (speed > 0.01) {
    const velocityAngle = Math.atan2(ball.vy, ball.vx);
    ball.targetAngle += normalizeAngleDelta(velocityAngle - ball.targetAngle) * driftCatchup;
  }
  ball.angle += normalizeAngleDelta(ball.targetAngle - ball.angle) * rotateCatchup;

  ball.trailX += (ball.x - ball.trailX) * 0.18;
  ball.trailY += (ball.y - ball.trailY) * 0.18;
}

function applyCursorInteraction() {
  const cursor = state.cursor;
  if (!cursor.active || !cursor.engaged) {
    return;
  }

  const moveX = cursor.x - cursor.prevX;
  const moveY = cursor.y - cursor.prevY;
  const speed = Math.hypot(moveX, moveY);
  const hasSweep = speed > 0.8;
  const tangentX = hasSweep ? moveX / speed : 0;
  const tangentY = hasSweep ? moveY / speed : 0;
  const normalX = -tangentY;
  const normalY = tangentX;

  for (const ball of state.balls) {
    const dx = ball.x - cursor.x;
    const dy = ball.y - cursor.y;
    const distance = Math.hypot(dx, dy) || 0.0001;
    const bodyRange = ball.radius + cursor.radius;

    if (distance < bodyRange) {
      const falloff = 1 - (distance / bodyRange);
      const impulse = 0.32 + (falloff * 1.45);
      const pushX = dx / distance;
      const pushY = dy / distance;
      ball.vx += pushX * impulse;
      ball.vy += pushY * impulse;
      limitBallSpeed(ball);
      applyCursorDeform(ball, pushX, pushY, impulse * 2.2);
      ball.flash = Math.max(ball.flash, falloff * 1.3);
    }

    if (!hasSweep) {
      continue;
    }

    const closest = getClosestPointOnSegment(ball.x, ball.y, cursor.prevX, cursor.prevY, cursor.x, cursor.y);
    const cutDx = ball.x - closest.x;
    const cutDy = ball.y - closest.y;
    const cutDistance = Math.hypot(cutDx, cutDy) || 0.0001;
    const cutRange = ball.radius + cursor.bladeRadius;

    if (cutDistance >= cutRange) {
      continue;
    }

    const falloff = 1 - (cutDistance / cutRange);
    const side = ((cutDx * normalX) + (cutDy * normalY)) >= 0 ? 1 : -1;
    const splitX = normalX * side;
    const splitY = normalY * side;
    const sliceImpulse = (speed * 0.09 * falloff) + (0.7 * falloff);
    const carry = speed * 0.012 * falloff;

    ball.vx += (splitX * sliceImpulse) + (tangentX * carry);
    ball.vy += (splitY * sliceImpulse) + (tangentY * carry);
    limitBallSpeed(ball);
    applyCursorDeform(ball, splitX, splitY, sliceImpulse * 1.9);

    if (falloff > 0.3) {
      recolor(ball);
    }
  }

  cursor.prevX += (cursor.x - cursor.prevX) * 0.32;
  cursor.prevY += (cursor.y - cursor.prevY) * 0.32;
}

function applyCohesion() {
  for (let i = 0; i < state.balls.length; i += 1) {
    for (let j = i + 1; j < state.balls.length; j += 1) {
      const a = state.balls[i];
      const b = state.balls[j];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const distance = Math.hypot(dx, dy) || 0.0001;
      const minDistance = a.radius + b.radius;
      const glueRange = minDistance * 2.35;

      if (distance <= minDistance || distance >= glueRange) {
        continue;
      }

      const nx = dx / distance;
      const ny = dy / distance;
      const falloff = 1 - ((distance - minDistance) / (glueRange - minDistance));
      const pull = falloff * 0.018;

      a.vx += nx * pull;
      a.vy += ny * pull;
      b.vx -= nx * pull;
      b.vy -= ny * pull;
    }
  }
}

function getEffectiveRadius(ball, px, py) {
  const dx = px - ball.x;
  const dy = py - ball.y;
  const cos = Math.cos(-ball.angle);
  const sin = Math.sin(-ball.angle);
  const rx = (dx * cos) - (dy * sin);
  const ry = (dx * sin) + (dy * cos);
  const ex = ball.baseRadius * ball.squashX;
  const ey = ball.baseRadius * ball.squashY;
  const q = Math.sqrt(((rx * rx) / (ex * ex)) + ((ry * ry) / (ey * ey)));

  if (q === 0) {
    return Math.max(ex, ey);
  }
  return Math.sqrt((dx * dx) + (dy * dy)) / q;
}

function computeField() {
  state.field.fill(0);
  for (let gy = 0; gy < state.rows; gy += 1) {
    const py = gy * GRID_STEP;
    for (let gx = 0; gx < state.cols; gx += 1) {
      const px = gx * GRID_STEP;
      let sum = 0;
      for (const ball of state.balls) {
        const dx = px - ball.x;
        const dy = py - ball.y;
        const dist2 = (dx * dx) + (dy * dy) + 0.0001;
        const localRadius = getEffectiveRadius(ball, px, py);
        sum += (localRadius * localRadius) / dist2;
      }
      state.field[(gy * state.cols) + gx] = sum;
    }
  }
}

function interp(p1, p2, v1, v2) {
  const t = (ISO - v1) / (v2 - v1);
  return {
    x: p1.x + ((p2.x - p1.x) * t),
    y: p1.y + ((p2.y - p1.y) * t),
  };
}

function drawMarchingSquares() {
  if (!state.tempCtx || !state.tempCanvas || !state.ctx) {
    return;
  }

  state.tempCtx.clearRect(0, 0, state.width, state.height);
  state.tempCtx.beginPath();

  for (let y = 0; y < state.rows - 1; y += 1) {
    for (let x = 0; x < state.cols - 1; x += 1) {
      const index = (y * state.cols) + x;
      const v1 = state.field[index];
      const v2 = state.field[index + 1];
      const v3 = state.field[index + state.cols + 1];
      const v4 = state.field[index + state.cols];

      const p1 = { x: x * GRID_STEP, y: y * GRID_STEP };
      const p2 = { x: (x + 1) * GRID_STEP, y: y * GRID_STEP };
      const p3 = { x: (x + 1) * GRID_STEP, y: (y + 1) * GRID_STEP };
      const p4 = { x: x * GRID_STEP, y: (y + 1) * GRID_STEP };

      const points = [];

      if ((v1 >= ISO) !== (v2 >= ISO)) {
        points.push(interp(p1, p2, v1, v2));
      }
      if ((v2 >= ISO) !== (v3 >= ISO)) {
        points.push(interp(p2, p3, v2, v3));
      }
      if ((v3 >= ISO) !== (v4 >= ISO)) {
        points.push(interp(p3, p4, v3, v4));
      }
      if ((v4 >= ISO) !== (v1 >= ISO)) {
        points.push(interp(p4, p1, v4, v1));
      }

      if (points.length === 2) {
        state.tempCtx.moveTo(points[0].x, points[0].y);
        state.tempCtx.lineTo(points[1].x, points[1].y);
      } else if (points.length === 4) {
        state.tempCtx.moveTo(points[0].x, points[0].y);
        state.tempCtx.lineTo(points[1].x, points[1].y);
        state.tempCtx.moveTo(points[2].x, points[2].y);
        state.tempCtx.lineTo(points[3].x, points[3].y);
      }
    }
  }

  state.tempCtx.lineWidth = 14;
  state.tempCtx.lineCap = "round";
  state.tempCtx.lineJoin = "round";
  state.tempCtx.strokeStyle = "#fff";
  state.tempCtx.stroke();

  state.tempCtx.globalCompositeOperation = "source-in";

  const averageHue = state.balls.reduce((sum, ball) => sum + ball.hue, 0) / state.balls.length;
  const gradient = state.tempCtx.createRadialGradient(
    state.width * 0.35,
    state.height * 0.3,
    20,
    state.width * 0.5,
    state.height * 0.5,
    state.width * 0.55,
  );

  gradient.addColorStop(0, "rgba(255,255,255,0.98)");
  gradient.addColorStop(0.12, `hsla(${averageHue}, 100%, 84%, 0.98)`);
  gradient.addColorStop(0.5, `hsla(${averageHue}, 88%, 62%, 0.98)`);
  gradient.addColorStop(1, `hsla(${averageHue}, 82%, 42%, 1)`);

  state.tempCtx.fillStyle = gradient;
  state.tempCtx.fillRect(0, 0, state.width, state.height);
  state.tempCtx.globalCompositeOperation = "source-over";

  state.tempCtx.lineWidth = 2;
  state.tempCtx.strokeStyle = "rgba(255,255,255,0.18)";
  state.tempCtx.stroke();

  state.ctx.save();
  state.ctx.filter = "blur(6px)";
  state.ctx.globalAlpha = 0.55;
  state.ctx.drawImage(state.tempCanvas, 0, 0, state.width, state.height);
  state.ctx.restore();
  state.ctx.drawImage(state.tempCanvas, 0, 0, state.width, state.height);
}

function drawHighlights() {
  if (!state.ctx) {
    return;
  }

  for (const ball of state.balls) {
    state.ctx.save();
    state.ctx.translate(ball.x, ball.y);
    state.ctx.rotate(ball.angle);
    state.ctx.shadowBlur = 20 + (ball.flash * 18);
    state.ctx.shadowColor = `hsla(${ball.hue}, 95%, 65%, ${0.16 + (ball.flash * 0.2)})`;
    state.ctx.beginPath();
    state.ctx.ellipse(
      -ball.baseRadius * 0.24,
      -ball.baseRadius * 0.28,
      ball.baseRadius * 0.22 * ball.squashX,
      ball.baseRadius * 0.14 * ball.squashY,
      -0.5,
      0,
      Math.PI * 2,
    );
    state.ctx.fillStyle = "rgba(255,255,255,0.18)";
    state.ctx.fill();
    state.ctx.restore();
  }
}

function tick() {
  if (!state.ctx || !state.running) {
    return;
  }

  state.ctx.clearRect(0, 0, state.width, state.height);

  for (const ball of state.balls) {
    ball.x += ball.vx;
    ball.y += ball.vy;
    limitBallSpeed(ball);
    updateSquash(ball);
    collideWalls(ball);
  }

  applyCursorInteraction();

  for (let i = 0; i < state.balls.length; i += 1) {
    for (let j = i + 1; j < state.balls.length; j += 1) {
      resolveCollision(state.balls[i], state.balls[j]);
      limitBallSpeed(state.balls[i]);
      limitBallSpeed(state.balls[j]);
    }
  }

  applyCohesion();
  computeField();
  drawMarchingSquares();
  drawHighlights();

  state.rafId = requestAnimationFrame(tick);
}

function startLoop() {
  if (!state.ctx || state.running || document.hidden) {
    return;
  }
  state.running = true;
  state.rafId = requestAnimationFrame(tick);
}

function stopLoop() {
  state.running = false;
  if (state.rafId) {
    cancelAnimationFrame(state.rafId);
    state.rafId = 0;
  }
}

function resolveTitle({ title, detail, stepId, isError }) {
  if (isError) {
    return title || detail || "Не удалось загрузить карту";
  }
  return STEP_TITLES[stepId] || title || detail || state.title;
}

function setTitle(nextTitle) {
  if (!refs.title) {
    return;
  }
  refs.title.textContent = nextTitle;
}

function showOverlay() {
  refs.overlay?.classList.remove("is-hidden");
  refs.overlay?.classList.toggle("is-error", state.isError);
  startLoop();
}

function boot() {
  if (!refs.overlay || !refs.canvas || !refs.scene) {
    return;
  }

  showOverlay();
  setTitle(state.title);

  if (state.initialized) {
    return;
  }

  state.ctx = refs.canvas.getContext("2d", { alpha: true });
  if (!state.ctx) {
    return;
  }

  state.initialized = true;
  initScene();
  window.addEventListener("resize", initScene);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopLoop();
      return;
    }
    if (!refs.overlay?.classList.contains("is-hidden")) {
      startLoop();
    }
  });
  refs.scene.addEventListener("pointerenter", handlePointerEnter);
  refs.scene.addEventListener("pointermove", handlePointerMove);
  refs.scene.addEventListener("pointerdown", handlePointerEnter);
  refs.scene.addEventListener("pointerleave", handlePointerLeave);
  startLoop();
}

function setState({ title = "", detail = "", isError = false, stepId = state.stepId } = {}) {
  boot();
  state.stepId = stepId || state.stepId;
  state.isError = Boolean(isError);
  state.title = resolveTitle({ title, detail, stepId: state.stepId, isError: state.isError });
  showOverlay();
  setTitle(state.title);
}

function hide() {
  refs.overlay?.classList.remove("is-error");
  refs.overlay?.classList.add("is-hidden");
  stopLoop();
}

window.EAOLoadingScreen = {
  boot,
  hide,
  setState,
};

boot();
