/**
 * particles.js  —  Rediseño completo: esfera 3D reactiva al audio de Gaby
 *
 * Modos:
 *   ÓRBITA   (idle/escuchando)  — 500 partículas flotando en anillos elípticos
 *   ESFERA   (hablando)         — partículas convergen en esfera 3D con olas de audio
 *
 * Transición suave entre ambos modos vía smoothstep interpolation.
 * La esfera rota lentamente en Y y se deforma con olas multi-frecuencia.
 */

"use strict";

// ── Configuración global ──────────────────────────────────────────────────────
const NUM_PARTICLES  = 500;
const SPHERE_RADIUS  = 185;         // Radio base de la esfera (px)
const SPHERE_ROT_SPD = 0.00055;     // Velocidad de rotación pasiva (rad/ms)
const GATHER_SPEED   = 0.022;       // Velocidad órbita→esfera (por frame 60fps)
const DISPERSE_SPEED = 0.009;       // Velocidad esfera→órbita

// ── Fibonacci sphere distribution ─────────────────────────────────────────────
// Distribuye N puntos UNIFORMEMENTE en la superficie de una esfera.
function fibonacciSphere(n) {
  const phi_g = (1 + Math.sqrt(5)) / 2;
  const pts   = [];
  for (let i = 0; i < n; i++) {
    const theta = Math.acos(1 - 2 * (i + 0.5) / n);
    const phi   = 2 * Math.PI * i / phi_g;
    pts.push({ theta, phi });
  }
  return pts;
}
const SPHERE_PTS = fibonacciSphere(NUM_PARTICLES);

// ── Paleta de colores ─────────────────────────────────────────────────────────
const PALETTE = [
  [139, 26,  74],  // vino
  [196, 66, 106],  // rosa vivo
  [212, 114, 138], // rosa dorado
  [245, 160, 181], // rosa pálido
  [107,  10,  48], // vino oscuro
  [ 90,   5,  35], // burdeos
  [220, 100, 150], // rosa brillante
];

// ── Capas de órbita ───────────────────────────────────────────────────────────
const ORBIT_LAYERS = [
  { count: 100, minR:  35, maxR:  95, speedBase: 0.0032 },
  { count: 200, minR:  95, maxR: 195, speedBase: 0.0018 },
  { count: 200, minR: 195, maxR: 310, speedBase: 0.0009 },
];

// ── Partícula ─────────────────────────────────────────────────────────────────
class Particle {
  constructor(index, layer) {
    this.index = index;

    // --- Parámetros de órbita ---
    this.angle    = Math.random() * Math.PI * 2;
    this.orbitR   = layer.minR + Math.random() * (layer.maxR - layer.minR);
    this.angSpd   = layer.speedBase * (0.7 + Math.random() * 0.6) * (Math.random() < 0.28 ? -1 : 1);
    this.noiseT   = Math.random() * 1000;
    this.noiseA   = 8 + Math.random() * 18;
    this.noiseF   = 0.5 + Math.random() * 1.4;
    this.noiseF2  = 0.3 + Math.random() * 0.9;

    // --- Parámetros de esfera (Fibonacci) ---
    const sp        = SPHERE_PTS[index];
    this.sTheta     = sp.theta;
    this.sPhi       = sp.phi;
    this.wavePhase  = Math.random() * Math.PI * 2;  // Fase única para las olas

    // --- Transición ---
    this.t       = 0;   // 0 = órbita, 1 = esfera
    this.x       = 0;
    this.y       = 0;
    this.zDepth  = 0;

    // --- Visual ---
    this.baseSize = 0.7 + Math.random() * 2.3;
    this.opBase   = 0.30 + Math.random() * 0.55;
    const c = PALETTE[Math.floor(Math.random() * PALETTE.length)];
    this.r = c[0]; this.g = c[1]; this.b = c[2];

    // Para draw()
    this.drawSize = this.baseSize;
    this.drawOp   = this.opBase;
  }

  update(amp, estado, sphereRotY, cx, cy, dtf) {
    // ── Transición ────────────────────────────────────────────────────────────
    const targetT = (estado === "hablando") ? 1.0 : 0.0;
    if (targetT > this.t) this.t = Math.min(1, this.t + GATHER_SPEED * dtf);
    else                  this.t = Math.max(0, this.t - DISPERSE_SPEED * dtf);
    const ease = this.t * this.t * (3 - 2 * this.t); // smoothstep

    // ── Posición ÓRBITA ───────────────────────────────────────────────────────
    this.noiseT += 0.004 * dtf;
    this.angle  += this.angSpd * dtf;

    const noiseR = this.orbitR
      + Math.sin(this.noiseT * this.noiseF)  * this.noiseA
      + Math.cos(this.noiseT * this.noiseF2) * (this.noiseA * 0.5);

    const ox = cx + Math.cos(this.angle) * noiseR;
    const oy = cy + Math.sin(this.angle) * noiseR * 0.38; // Elipse plana (perspectiva)

    // ── Posición ESFERA (3D) ──────────────────────────────────────────────────
    const t_s = Date.now() * 0.001;

    // Tres modos de ola para máxima riqueza visual
    const w1 = Math.sin(this.sTheta * 2.8 - t_s * 1.8 + this.wavePhase)       * amp * 60;
    const w2 = Math.cos(this.sPhi   * 3.5 + t_s * 1.4 + this.wavePhase * 0.6) * amp * 38;
    const w3 = Math.sin(this.sTheta * 5   + this.sPhi * 2.2 - t_s * 2.8)       * amp * 22;
    const sr = SPHERE_RADIUS + w1 + w2 + w3;

    // 3D → 2D con rotación en Y y proyección perspectiva
    const rotPhi = this.sPhi + sphereRotY;
    const s3x = Math.sin(this.sTheta) * Math.cos(rotPhi) * sr;
    const s3y = Math.cos(this.sTheta) * sr;
    const s3z = Math.sin(this.sTheta) * Math.sin(rotPhi) * sr;

    const fov   = 650;
    const pScale = fov / (fov + s3z);  // perspectiva: z>0 = más lejos = más pequeño
    const sx = cx + s3x * pScale;
    const sy = cy + s3y * pScale * 0.85; // leve achatamiento vertical

    // ── Interpolar ────────────────────────────────────────────────────────────
    this.x      = ox + (sx - ox) * ease;
    this.y      = oy + (sy - oy) * ease;
    this.zDepth = s3z * ease;  // Para depth-sort en esfera

    // Tamaño con perspectiva
    this.drawSize = this.baseSize * (ease > 0.1 ? (0.6 + pScale * 0.4) : 1) ;

    // Opacidad: más brillante al frente, más intensa con audio
    const frontBoost = ease > 0.2 ? (pScale > 1 ? 1.0 : 0.5 + pScale * 0.5) : 1.0;
    this.drawOp = Math.min(0.92, this.opBase * frontBoost + amp * 0.35);
  }

  draw(ctx) {
    ctx.beginPath();
    ctx.arc(this.x, this.y, Math.max(0.4, this.drawSize), 0, Math.PI * 2);
    ctx.fillStyle = `rgba(${this.r},${this.g},${this.b},${this.drawOp})`;

    // Glow para partículas grandes o "frontales"
    if (this.drawSize > 2.0 || this.zDepth < -80) {
      ctx.shadowBlur  = 7 + Math.abs(this.zDepth) * 0.04;
      ctx.shadowColor = `rgb(${this.r},${this.g},${this.b})`;
    }
    ctx.fill();
    ctx.shadowBlur = 0;
  }
}

// ── Sistema de partículas ──────────────────────────────────────────────────────
class ParticleSystem {
  constructor(canvas) {
    this.canvas      = typeof canvas === "string" ? document.getElementById(canvas) : canvas;
    this.ctx         = this.canvas.getContext("2d");
    this.particles   = [];
    this.estado      = "durmiendo";
    this.amplitude   = 0;
    this.ampSmooth   = 0;
    this.sphereRotY  = 0;
    this.lastTime    = performance.now();
    this._rafId      = null;

    this._resize();
    this._build();
    window.addEventListener("resize", () => this._resize());
  }

  _resize() {
    this.canvas.width  = window.innerWidth;
    this.canvas.height = window.innerHeight;
    this.cx = this.canvas.width  / 2;
    this.cy = this.canvas.height / 2;
  }

  _build() {
    this.particles = [];
    let idx = 0;
    for (const layer of ORBIT_LAYERS) {
      for (let i = 0; i < layer.count; i++, idx++) {
        this.particles.push(new Particle(idx % NUM_PARTICLES, layer));
      }
    }
  }

  setEstado(e)    { this.estado    = e; }
  setAmplitude(a) { this.amplitude = a; }

  _tick(now) {
    const dt  = Math.min(now - this.lastTime, 50);
    this.lastTime = now;
    const dtf = dt / 16.667;  // Normalizado a 60 fps

    // Low-pass en amplitud
    this.ampSmooth += (this.amplitude - this.ampSmooth) * 0.13;

    // Rotar esfera (más rápido al hablar)
    const rotSpd = this.estado === "hablando"
      ? SPHERE_ROT_SPD * (1 + this.ampSmooth * 2.5)
      : SPHERE_ROT_SPD;
    this.sphereRotY += rotSpd * dt;

    this._draw(dtf);
    this._rafId = requestAnimationFrame(t => this._tick(t));
  }

  _draw(dtf) {
    const { ctx, canvas, cx, cy } = this;
    const W = canvas.width, H = canvas.height;

    // Fondo con estela (trail) — valor bajo = rastro más largo
    ctx.fillStyle = "rgba(8, 0, 5, 0.22)";
    ctx.fillRect(0, 0, W, H);

    // Resplandor central
    const glowR = 60 + this.ampSmooth * 120;
    const gi    = 0.06 + this.ampSmooth * 0.22;
    const grd   = ctx.createRadialGradient(cx, cy, 0, cx, cy, glowR);

    if (this.estado === "hablando") {
      grd.addColorStop(0,   `rgba(196, 66, 106, ${gi + 0.12})`);
      grd.addColorStop(0.45,`rgba(139, 26,  74, ${gi * 0.45})`);
    } else if (this.estado === "escuchando") {
      grd.addColorStop(0,   "rgba(74, 144, 217, 0.07)");
      grd.addColorStop(0.45,"rgba(42,  80, 150, 0.03)");
    } else {
      grd.addColorStop(0,   "rgba(139, 26, 74, 0.05)");
      grd.addColorStop(0.45,"rgba( 60,  5, 30, 0.02)");
    }
    grd.addColorStop(1, "rgba(0,0,0,0)");
    ctx.beginPath();
    ctx.arc(cx, cy, glowR, 0, Math.PI * 2);
    ctx.fillStyle = grd;
    ctx.fill();

    // Actualizar partículas
    for (const p of this.particles) {
      p.update(this.ampSmooth, this.estado, this.sphereRotY, cx, cy, dtf);
    }

    // Depth-sort solo cuando están en esfera (promedio t > 0.3)
    if (this.particles[0] && this.particles[0].t > 0.3) {
      this.particles.sort((a, b) => a.zDepth - b.zDepth);
    }

    // Dibujar
    for (const p of this.particles) p.draw(ctx);
  }

  start() {
    if (this._rafId) return;
    this.lastTime = performance.now();
    this._rafId   = requestAnimationFrame(t => this._tick(t));
  }

  stop() {
    if (this._rafId) { cancelAnimationFrame(this._rafId); this._rafId = null; }
  }
}

window.ParticleSystem = ParticleSystem;
