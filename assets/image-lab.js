(() => {
  'use strict';

  // Exact OpenCV cv2.cvtColor(BGR, cv2.COLOR_BGR2HSV) conversion.
  function rgbToOpenCvHsv(r, g, b) {
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    const d = max - min;
    const v = max;
    const s = max === 0 ? 0 : Math.round((255 * d) / max);
    let hDeg = 0;
    if (d !== 0) {
      if (max === r) hDeg = 60 * (((g - b) / d) % 6);
      else if (max === g) hDeg = 60 * ((b - r) / d + 2);
      else hDeg = 60 * ((r - g) / d + 4);
      if (hDeg < 0) hDeg += 360;
    }
    const h = Math.round(hDeg / 2) % 180;
    return [h, s, v];
  }

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  // Preset ranges aligned with workshop-hsv.html.
  const PRESETS = {
    yellow: {
      hsv: { hMin: 20, hMax: 35, sMin: 110, sMax: 255, vMin: 70, vMax: 255 },
      rgb: { rMin: 180, rMax: 255, gMin: 160, gMax: 255, bMin: 0, bMax: 110 }
    },
    pink: {
      hsv: { hMin: 160, hMax: 10, sMin: 90, sMax: 255, vMin: 60, vMax: 255 },
      rgb: { rMin: 170, rMax: 255, gMin: 0, gMax: 125, bMin: 20, bMax: 170 }
    },
    green: {
      hsv: { hMin: 38, hMax: 85, sMin: 80, sMax: 255, vMin: 50, vMax: 255 },
      rgb: { rMin: 0, rMax: 115, gMin: 120, gMax: 255, bMin: 0, bMax: 130 }
    },
    blue: {
      hsv: { hMin: 95, hMax: 130, sMin: 90, sMax: 255, vMin: 60, vMax: 255 },
      rgb: { rMin: 0, rMax: 100, gMin: 50, gMax: 160, bMin: 150, bMax: 255 }
    },
    reset: {
      hsv: { hMin: 0, hMax: 179, sMin: 0, sMax: 255, vMin: 0, vMax: 255 },
      rgb: { rMin: 0, rMax: 255, gMin: 0, gMax: 255, bMin: 0, bMax: 255 }
    }
  };

  // ---------- Built-in Canvas Scene Generators (480x320, zero network requests) ----------
  function buildSceneStickyNotes() {
    const W = 480;
    const H = 320;
    const c = document.createElement('canvas');
    c.width = W;
    c.height = H;
    const ctx = c.getContext('2d');

    // 1. Left wood desk (warm yellow-brown ~ RGB [195, 148, 92], H ≈ 16)
    ctx.fillStyle = 'rgb(195, 148, 92)';
    ctx.fillRect(0, 0, W, H);

    // Subtle wood grain stripes
    for (let y = 0; y < H; y += 2) {
      const wave = Math.sin(y * 0.09) + 0.5 * Math.cos(y * 0.23);
      if (wave > 0.65) {
        ctx.fillStyle = 'rgb(183, 137, 83)';
        ctx.fillRect(0, y, W, 2);
      } else if (wave < -0.65) {
        ctx.fillStyle = 'rgb(205, 158, 102)';
        ctx.fillRect(0, y, W, 2);
      }
    }
    // Wood plank joint line
    ctx.fillStyle = 'rgb(162, 118, 68)';
    ctx.fillRect(0, 156, 210, 2);

    // 2. Right half: A4 white paper (RGB [242, 241, 238])
    const px0 = 204, py0 = 18, pw = 256, ph = 284;
    // Soft table shadow under paper edge
    ctx.fillStyle = 'rgb(142, 106, 64)';
    ctx.fillRect(px0 + 3, py0 + 3, pw, ph);

    ctx.fillStyle = 'rgb(242, 241, 238)';
    ctx.fillRect(px0, py0, pw, ph);
    ctx.strokeStyle = 'rgb(212, 210, 204)';
    ctx.lineWidth = 1;
    ctx.strokeRect(px0 + 0.5, py0 + 0.5, pw - 1, ph - 1);

    // Diagonal shadow line y = shadowLineY(x): cuts right across yellow sticky note & paper
    // From (222, 128) to (326, 58) => slope = -70 / 104
    const shadowLineY = x => 128 - ((x - 222) * 70) / 104;

    // Shadow on A4 white paper (drawn cleanly before sticky notes)
    ctx.save();
    ctx.beginPath();
    ctx.rect(px0, py0, pw, ph);
    ctx.clip();
    ctx.fillStyle = 'rgb(150, 149, 147)';
    ctx.beginPath();
    ctx.moveTo(204, shadowLineY(204));
    ctx.lineTo(460, shadowLineY(460));
    ctx.lineTo(460, 302);
    ctx.lineTo(204, 302);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // 3. Pink sticky note (RGB [242, 88, 138], H ≈ 170)
    const pkX = 344, pkY = 52, pkS = 94;
    ctx.fillStyle = 'rgba(0, 0, 0, 0.12)';
    ctx.fillRect(pkX + 3, pkY + 3, pkS, pkS);
    ctx.fillStyle = 'rgb(242, 88, 138)';
    ctx.fillRect(pkX, pkY, pkS, pkS);
    // Slight darker lower fold on pink note for realism
    ctx.fillStyle = 'rgb(218, 72, 120)';
    ctx.fillRect(pkX, pkY + pkS - 8, pkS, 8);

    // 4. Green tape roll (RGB [65, 175, 85], H ≈ 55)
    const gx = 266, gy = 232;
    // Cast shadow
    ctx.fillStyle = 'rgba(0, 0, 0, 0.18)';
    ctx.beginPath();
    ctx.ellipse(gx + 5, gy + 6, 43, 41, 0, 0, Math.PI * 2);
    ctx.fill();
    // Outer tape body
    ctx.fillStyle = 'rgb(65, 175, 85)';
    ctx.beginPath();
    ctx.arc(gx, gy, 42, 0, Math.PI * 2);
    ctx.fill();
    // Side rim shading (lower V, same H)
    ctx.strokeStyle = 'rgb(48, 134, 64)';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.arc(gx, gy, 40, 0.15 * Math.PI, 0.95 * Math.PI);
    ctx.stroke();
    // Cardboard inner core
    ctx.fillStyle = 'rgb(184, 152, 108)';
    ctx.beginPath();
    ctx.arc(gx, gy, 24, 0, Math.PI * 2);
    ctx.fill();
    // Hollow center showing shaded paper
    ctx.fillStyle = 'rgb(150, 149, 147)';
    ctx.beginPath();
    ctx.arc(gx, gy, 19, 0, Math.PI * 2);
    ctx.fill();

    // 5. Blue ballpoint pen on left wood desk (RGB [55, 115, 215], H ≈ 109)
    ctx.save();
    ctx.translate(116, 218);
    ctx.rotate(-0.38);
    // Pen drop shadow
    ctx.fillStyle = 'rgba(0, 0, 0, 0.22)';
    ctx.fillRect(-72, 5, 140, 13);
    // Silver tip cone
    ctx.fillStyle = 'rgb(198, 202, 208)';
    ctx.beginPath();
    ctx.moveTo(68, -5);
    ctx.lineTo(86, 0);
    ctx.lineTo(68, 5);
    ctx.closePath();
    ctx.fill();
    // Pen barrel
    ctx.fillStyle = 'rgb(55, 115, 215)';
    ctx.fillRect(-72, -6, 140, 12);
    // Subtle highlight stripe along barrel (higher V, same blue H)
    ctx.fillStyle = 'rgb(88, 142, 232)';
    ctx.fillRect(-70, -4, 136, 3);
    // Metal clip
    ctx.fillStyle = 'rgb(212, 216, 222)';
    ctx.fillRect(-66, -8, 36, 3);
    ctx.restore();

    // 6. Yellow sticky note (x: 222..326, y: 42..146)
    // Paint pixel-exact values directly into ImageData so:
    //   lit area    = RGB [250, 225, 70]  -> OpenCV HSV [26, 184, 250]
    //   shadow area = RGB [125, 112, 35]  -> OpenCV HSV [26, 184, 125]
    //   specular corner = RGB [252, 249, 225]
    const imgData = ctx.getImageData(0, 0, W, H);
    const d = imgData.data;
    const yx0 = 222, yy0 = 42, yx1 = 326, yy1 = 146;
    for (let y = yy0; y < yy1; y++) {
      for (let x = yx0; x < yx1; x++) {
        const idx = (y * W + x) * 4;
        const cutY = shadowLineY(x);
        const isGlare = (x - yx0) + (y - yy0) < 26;
        if (isGlare) {
          d[idx] = 252;
          d[idx + 1] = 249;
          d[idx + 2] = 225;
          d[idx + 3] = 255;
        } else if (y < cutY) {
          d[idx] = 250;
          d[idx + 1] = 225;
          d[idx + 2] = 70;
          d[idx + 3] = 255;
        } else {
          d[idx] = 125;
          d[idx + 1] = 112;
          d[idx + 2] = 35;
          d[idx + 3] = 255;
        }
      }
    }
    ctx.putImageData(imgData, 0, 0);

    // Thin subtle border around yellow sticky note top/left edges
    ctx.strokeStyle = 'rgb(212, 190, 56)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(yx0 + 0.5, yy1 - 0.5);
    ctx.lineTo(yx0 + 0.5, yy0 + 0.5);
    ctx.lineTo(yx1 - 0.5, yy0 + 0.5);
    ctx.stroke();

    return {
      canvas: c,
      defaultLoupe: { x: 274, y: 92 }, // right on the lit/shadow boundary of yellow sticky note
      label: '範例 1：便利貼與陰影 (480×320)'
    };
  }

  function buildSceneBlocksAndFruit() {
    const W = 480;
    const H = 320;
    const c = document.createElement('canvas');
    c.width = W;
    c.height = H;
    const ctx = c.getContext('2d');

    // Light gray-white tabletop
    ctx.fillStyle = 'rgb(234, 233, 230)';
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = 'rgb(224, 222, 218)';
    ctx.fillRect(0, 296, W, 24);

    // Helper for soft contact shadow
    const dropShadow = (cx, cy, rx, ry) => {
      ctx.fillStyle = 'rgba(23, 24, 26, 0.14)';
      ctx.beginPath();
      ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
      ctx.fill();
    };

    // 1. Red Apple (top-left orange-red H≈4 -> magenta-red H≈175, shaded bottom V↓)
    const ax = 104, ay = 112, ar = 48;
    dropShadow(ax + 6, ay + ar - 4, 44, 14);

    // Draw pixel-accurate shaded apple so it spans H=4 and H=175 cleanly across 0 seam
    const tmpImg = ctx.getImageData(0, 0, W, H);
    const td = tmpImg.data;
    for (let y = ay - ar - 2; y <= ay + ar + 2; y++) {
      for (let x = ax - ar - 2; x <= ax + ar + 2; x++) {
        if (x < 0 || x >= W || y < 0 || y >= H) continue;
        const dx = (x - ax) / ar;
        const dy = (y - ay) / (ar * 0.94);
        // Slight apple indentation at top/bottom
        const indent = 0.12 * Math.exp(-dx * dx * 10) * (dy < 0 ? 1 : 0.4);
        const r2 = dx * dx + (dy + indent) * (dy + indent);
        if (r2 <= 1) {
          const z = Math.sqrt(Math.max(0, 1 - r2));
          // Light direction from top-left (-0.45, -0.55, 0.7)
          const ndotl = clamp(-0.45 * dx - 0.55 * dy + 0.7 * z, 0, 1);
          const vScale = 0.52 + 0.48 * ndotl;
          // Blend hue across apple: left-top side H≈4 (232,62,36), right-bottom side H≈175 (220,42,72)
          const t = clamp((dx + 0.65) / 1.3, 0, 1);
          let r = (232 * (1 - t) + 220 * t) * vScale;
          let g = (62 * (1 - t) + 42 * t) * vScale;
          let b = (36 * (1 - t) + 72 * t) * vScale;
          // Crisp small specular dot
          const spec = Math.pow(clamp(-0.3 * dx - 0.4 * dy + 0.85 * z, 0, 1), 24);
          r = clamp(Math.round(r + spec * 120), 0, 255);
          g = clamp(Math.round(g + spec * 120), 0, 255);
          b = clamp(Math.round(b + spec * 120), 0, 255);
          const idx = (y * W + x) * 4;
          td[idx] = r;
          td[idx + 1] = g;
          td[idx + 2] = b;
          td[idx + 3] = 255;
        }
      }
    }
    ctx.putImageData(tmpImg, 0, 0);

    // Stem & leaf
    ctx.strokeStyle = 'rgb(96, 62, 34)';
    ctx.lineWidth = 4;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(ax, ay - ar + 8);
    ctx.quadraticCurveTo(ax + 3, ay - ar - 8, ax + 9, ay - ar - 12);
    ctx.stroke();
    ctx.fillStyle = 'rgb(62, 164, 74)';
    ctx.beginPath();
    ctx.ellipse(ax + 17, ay - ar - 3, 13, 6, -0.3, 0, Math.PI * 2);
    ctx.fill();

    // 2. Yellow Banana (lit H=26 top, shaded H=26 bottom)
    dropShadow(246, 126, 60, 13);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(186, 102);
    ctx.quadraticCurveTo(246, 136, 306, 86);
    ctx.quadraticCurveTo(312, 78, 304, 72);
    ctx.quadraticCurveTo(248, 104, 192, 86);
    ctx.quadraticCurveTo(182, 92, 186, 102);
    ctx.closePath();
    ctx.fillStyle = 'rgb(246, 218, 62)';
    ctx.fill();
    // Shaded underside of banana
    ctx.save();
    ctx.clip();
    ctx.fillStyle = 'rgb(165, 145, 40)';
    ctx.beginPath();
    ctx.moveTo(182, 102);
    ctx.quadraticCurveTo(246, 136, 312, 86);
    ctx.lineTo(312, 146);
    ctx.lineTo(182, 146);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    // Tips
    ctx.fillStyle = 'rgb(112, 92, 42)';
    ctx.fillRect(184, 92, 6, 6);
    ctx.fillRect(302, 72, 6, 7);
    ctx.restore();

    // 3. Green 3D Isometric Wooden Block (same H=66, 3 brightness levels)
    const bx = 388, by = 104;
    dropShadow(bx + 4, by + 44, 46, 14);
    // Top face
    ctx.fillStyle = 'rgb(72, 196, 95)';
    ctx.beginPath();
    ctx.moveTo(bx, by - 40);
    ctx.lineTo(bx + 38, by - 20);
    ctx.lineTo(bx, by);
    ctx.lineTo(bx - 38, by - 20);
    ctx.closePath();
    ctx.fill();
    // Left face
    ctx.fillStyle = 'rgb(54, 152, 72)';
    ctx.beginPath();
    ctx.moveTo(bx - 38, by - 20);
    ctx.lineTo(bx, by);
    ctx.lineTo(bx, by + 42);
    ctx.lineTo(bx - 38, by + 22);
    ctx.closePath();
    ctx.fill();
    // Right face
    ctx.fillStyle = 'rgb(38, 110, 51)';
    ctx.beginPath();
    ctx.moveTo(bx, by);
    ctx.lineTo(bx + 38, by - 20);
    ctx.lineTo(bx + 38, by + 22);
    ctx.lineTo(bx, by + 42);
    ctx.closePath();
    ctx.fill();

    // 4. Blue Cup (cylindrical V shading, H ≈ 109)
    const cx0 = 136, cy0 = 224;
    dropShadow(cx0 + 6, cy0 + 48, 42, 12);
    // Cup body (vertical strips for cylindrical shading without CSS gradients)
    const cupTopY = cy0 - 38, cupBotY = cy0 + 42;
    const topHalfW = 36, botHalfW = 28;
    const cupImg = ctx.getImageData(0, 0, W, H);
    const cd = cupImg.data;
    for (let y = cupTopY; y <= cupBotY; y++) {
      const fy = (y - cupTopY) / (cupBotY - cupTopY);
      const hw = topHalfW * (1 - fy) + botHalfW * fy;
      const xStart = Math.round(cx0 - hw);
      const xEnd = Math.round(cx0 + hw);
      for (let x = xStart; x <= xEnd; x++) {
        const nx = (x - cx0) / hw; // -1..1
        const light = clamp(0.65 - 0.32 * nx + 0.12 * (1 - Math.abs(nx)), 0.35, 1);
        const idx = (y * W + x) * 4;
        cd[idx] = Math.round(62 * light);
        cd[idx + 1] = Math.round(132 * light);
        cd[idx + 2] = Math.round(240 * light);
        cd[idx + 3] = 255;
      }
    }
    ctx.putImageData(cupImg, 0, 0);
    // Bottom curve
    ctx.fillStyle = 'rgb(44, 96, 178)';
    ctx.beginPath();
    ctx.ellipse(cx0, cupBotY, botHalfW, 9, 0, 0, Math.PI);
    ctx.fill();
    // Top rim & dark interior
    ctx.fillStyle = 'rgb(76, 142, 242)';
    ctx.beginPath();
    ctx.ellipse(cx0, cupTopY, topHalfW, 11, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = 'rgb(26, 56, 114)';
    ctx.beginPath();
    ctx.ellipse(cx0, cupTopY, topHalfW - 5, 7, 0, 0, Math.PI * 2);
    ctx.fill();

    // 5. Orange Ball (sphere with bright & dark V, constant H ≈ 14)
    const ox = 318, oy = 222, or = 46;
    dropShadow(ox + 7, oy + or - 2, 42, 12);
    const ballImg = ctx.getImageData(0, 0, W, H);
    const bd = ballImg.data;
    for (let y = oy - or; y <= oy + or; y++) {
      for (let x = ox - or; x <= ox + or; x++) {
        const dx = (x - ox) / or;
        const dy = (y - oy) / or;
        const r2 = dx * dx + dy * dy;
        if (r2 <= 1) {
          const z = Math.sqrt(1 - r2);
          const ndotl = clamp(-0.5 * dx - 0.55 * dy + 0.67 * z, 0, 1);
          const vScale = 0.45 + 0.55 * ndotl;
          const idx = (y * W + x) * 4;
          bd[idx] = Math.round(248 * vScale);
          bd[idx + 1] = Math.round(134 * vScale);
          bd[idx + 2] = Math.round(32 * vScale);
          bd[idx + 3] = 255;
        }
      }
    }
    ctx.putImageData(ballImg, 0, 0);

    return {
      canvas: c,
      defaultLoupe: { x: 104, y: 112 },
      label: '範例 2：彩色積木與水果 (480×320)'
    };
  }

  // ---------- Connected Component Finder (4-connected BFS with zero per-frame alloc) ----------
  function findLargestComponent(mask, w, h, visited, queue) {
    const step = w * h > 200000 ? 2 : 1;
    const cw = Math.ceil(w / step);
    const ch = Math.ceil(h / step);
    const total = cw * ch;
    visited.fill(0, 0, total);

    let bestCount = 0;
    let bestSumX = 0;
    let bestSumY = 0;
    let bestMinX = cw;
    let bestMaxX = 0;
    let bestMinY = ch;
    let bestMaxY = 0;

    for (let gy = 0; gy < ch; gy++) {
      const py = gy * step;
      for (let gx = 0; gx < cw; gx++) {
        const cell = gy * cw + gx;
        if (visited[cell]) continue;
        const px = gx * step;
        if (!mask[py * w + px]) continue;

        let head = 0;
        let tail = 0;
        queue[tail++] = cell;
        visited[cell] = 1;

        let count = 0;
        let sumX = 0;
        let sumY = 0;
        let minX = gx;
        let maxX = gx;
        let minY = gy;
        let maxY = gy;

        while (head < tail) {
          const cur = queue[head++];
          const cy = Math.floor(cur / cw);
          const cx = cur - cy * cw;

          count++;
          sumX += cx;
          sumY += cy;
          if (cx < minX) minX = cx;
          if (cx > maxX) maxX = cx;
          if (cy < minY) minY = cy;
          if (cy > maxY) maxY = cy;

          // 4 neighbors
          if (cx > 0) {
            const n = cur - 1;
            if (!visited[n] && mask[(cy * step) * w + (cx - 1) * step]) {
              visited[n] = 1;
              queue[tail++] = n;
            }
          }
          if (cx + 1 < cw) {
            const n = cur + 1;
            if (!visited[n] && mask[(cy * step) * w + (cx + 1) * step]) {
              visited[n] = 1;
              queue[tail++] = n;
            }
          }
          if (cy > 0) {
            const n = cur - cw;
            if (!visited[n] && mask[((cy - 1) * step) * w + cx * step]) {
              visited[n] = 1;
              queue[tail++] = n;
            }
          }
          if (cy + 1 < ch) {
            const n = cur + cw;
            if (!visited[n] && mask[((cy + 1) * step) * w + cx * step]) {
              visited[n] = 1;
              queue[tail++] = n;
            }
          }
        }

        if (count > bestCount) {
          bestCount = count;
          bestSumX = sumX;
          bestSumY = sumY;
          bestMinX = minX;
          bestMaxX = maxX;
          bestMinY = minY;
          bestMaxY = maxY;
        }
      }
    }

    if (bestCount === 0) return null;
    const minX = bestMinX * step;
    const minY = bestMinY * step;
    const maxX = Math.min(w - 1, bestMaxX * step + step - 1);
    const maxY = Math.min(h - 1, bestMaxY * step + step - 1);
    const cx = Math.round((bestSumX / bestCount) * step + (step - 1) / 2);
    const cy = Math.round((bestSumY / bestCount) * step + (step - 1) / 2);

    // Count exact mask pixels inside bounding box if step > 1, else bestCount is exact
    let area = bestCount;
    if (step > 1) {
      let exact = 0;
      for (let y = minY; y <= maxY; y++) {
        const row = y * w;
        for (let x = minX; x <= maxX; x++) {
          if (mask[row + x]) exact++;
        }
      }
      area = exact;
    }

    return { minX, minY, maxX, maxY, cx, cy, area };
  }

  // ---------- Mount Controller ----------
  let mountCounter = 0;
  let activeMountForPaste = null;

  function createLab(mount) {
    if (mount.dataset.ilabReady === '1') return;
    mount.dataset.ilabReady = '1';
    const uid = ++mountCounter;
    const standaloneHref = mount.getAttribute('data-standalone') || '';
    const isFullpage = mount.getAttribute('data-fullpage') === '1';

    const state = {
      sourceId: 'scene1',
      mode: 'rgb', // 'rgb' | 'gray' | 'binary' | 'mask'
      binaryThresh: 128,
      filterSpace: 'hsv', // 'hsv' | 'rgb'
      displayMode: 'dim', // 'dim' | 'black' | 'bw'
      activePreset: 'yellow', // 'yellow' | 'pink' | 'green' | 'blue' | 'reset' | null
      showBbox: true,
      hsv: { ...PRESETS.yellow.hsv },
      rgb: { ...PRESETS.yellow.rgb },
      loupeX: 274,
      loupeY: 92,
      w: 480,
      h: 320,
      srcR: null,
      srcG: null,
      srcB: null,
      srcGray: null,
      srcH: null,
      srcS: null,
      srcV: null,
      maskBuf: null,
      outImageData: null,
      ccVisited: null,
      ccQueue: null,
      lastBbox: null,
      fileName: '範例 1：便利貼與陰影 (480×320)'
    };

    // Build DOM cleanly
    const root = document.createElement('section');
    root.className = 'ilab' + (isFullpage ? ' ilab-fullpage' : '');
    root.setAttribute('aria-label', '電腦影像與色彩遮罩互動實驗室');

    root.innerHTML = `
      <div class="ilab-toolbar">
        <div class="ilab-sources" role="group" aria-label="圖片來源">
          <button type="button" class="ilab-btn ilab-btn-sm" data-src="scene1" aria-pressed="true">範例 1：便利貼與陰影</button>
          <button type="button" class="ilab-btn ilab-btn-sm" data-src="scene2" aria-pressed="false">範例 2：彩色積木與水果</button>
          <button type="button" class="ilab-btn ilab-btn-sm" data-action="upload">匯入自己的圖片…</button>
          <input type="file" class="ilab-file-input" accept="image/*" aria-label="選擇圖片檔案">
        </div>
        ${standaloneHref ? `<a class="ilab-ext" href="${standaloneHref}" target="_blank" rel="noopener">獨立大視窗開啟</a>` : ''}
      </div>

      <div class="ilab-modes" role="group" aria-label="影像模式">
        <button type="button" class="ilab-btn" data-mode="rgb" aria-pressed="true">1. 彩色 (RGB)</button>
        <button type="button" class="ilab-btn" data-mode="gray" aria-pressed="false">2. 灰階 (0–255)</button>
        <button type="button" class="ilab-btn" data-mode="binary" aria-pressed="false">3. 黑白二值化</button>
        <button type="button" class="ilab-btn" data-mode="mask" aria-pressed="false">4. 色彩遮罩濾鏡 (RGB vs HSV)</button>
      </div>

      <div class="ilab-stage">
        <div class="ilab-canvas-col">
          <div class="ilab-canvas-wrap" data-role="dropzone">
            <canvas class="ilab-canvas" width="480" height="320" aria-label="影像實驗室畫布"></canvas>
          </div>
          <div class="ilab-canvas-foot">
            <span data-role="canvas-hint">在圖上移動滑鼠看像素；可拖放或貼上（Ctrl+V）圖片。</span>
            <span class="ilab-pick-status" data-role="pick-status"></span>
            <span class="ilab-file-badge" data-role="file-badge" hidden></span>
          </div>
        </div>

        <p class="ilab-tip" data-role="mode-tip"></p>

        <aside class="ilab-loupe" aria-label="9×9 像素放大鏡">
          <div class="ilab-loupe-body">
            <canvas class="ilab-loupe-canvas" width="144" height="144" aria-label="游標周圍 9×9 像素格子"></canvas>
            <div class="ilab-loupe-data">
            <div class="ilab-loupe-head">
              <span class="ilab-loupe-title">9×9 像素放大鏡</span>
              <span class="ilab-loupe-sub" data-role="loupe-coord">(274, 92)</span>
            </div>
            <dl class="ilab-readouts">
              <dt>彩色 RGB</dt>
              <dd><span class="ilab-swatch" data-val="swatch"></span><span data-val="rgb">250, 225, 70</span></dd>
              <dt>灰階亮度</dt>
              <dd data-val="gray">218</dd>
              <dt>OpenCV HSV</dt>
              <dd data-val="hsv">26, 184, 250</dd>
              <dt data-mask-row hidden>遮罩輸出</dt>
              <dd data-mask-row hidden data-val="mask">255 (白・選中)</dd>
            </dl>
            </div>
          </div>
        </aside>

      <div class="ilab-panels">
      <div class="ilab-controls" data-role="binary-panel" hidden>
        <div class="ilab-single-slider">
          <label for="ilab-${uid}-thresh">亮度門檻（Threshold）</label>
          <input id="ilab-${uid}-thresh" class="ilab-range" type="range" min="0" max="255" value="128" data-bind="binaryThresh">
          <span class="ilab-mono-val" data-out="binaryThresh">128</span>
        </div>
      </div>

      <div class="ilab-controls" data-role="mask-panel" hidden>
        <div class="ilab-ctrl-row">
          <span class="ilab-ctrl-label">篩選方式</span>
          <div class="ilab-btn-group" role="group" aria-label="篩選色彩空間">
            <button type="button" class="ilab-btn ilab-btn-sm" data-space="rgb" aria-pressed="false">用 RGB 篩選</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-space="hsv" aria-pressed="true">用 HSV 篩選</button>
          </div>
        </div>

        <div class="ilab-ctrl-row">
          <span class="ilab-ctrl-label">畫面呈現</span>
          <div class="ilab-btn-group" role="group" aria-label="遮罩呈現方式">
            <button type="button" class="ilab-btn ilab-btn-sm" data-display="dim" aria-pressed="true">其他變淡灰</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-display="black" aria-pressed="false">其他變全黑</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-display="bw" aria-pressed="false">黑白遮罩圖</button>
          </div>
        </div>

        <div class="ilab-ctrl-row">
          <span class="ilab-ctrl-label">快捷預設</span>
          <div class="ilab-btn-group" role="group" aria-label="顏色預設">
            <button type="button" class="ilab-btn ilab-btn-sm" data-preset="yellow" aria-pressed="true">找黃色</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-preset="pink" aria-pressed="false">找粉紅／紅</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-preset="green" aria-pressed="false">找綠色</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-preset="blue" aria-pressed="false">找藍色</button>
            <button type="button" class="ilab-btn ilab-btn-sm" data-preset="reset" aria-pressed="false">全部重設</button>
          </div>
        </div>

        <div class="ilab-channel-grid" data-role="hsv-sliders">
          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">H 色相 (0–179)</span>
              <span class="ilab-wrap-badge" data-role="h-wrap-badge" hidden>跨過 0 接縫</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-hMin">H min</label>
              <input id="ilab-${uid}-hMin" class="ilab-range" type="range" min="0" max="179" value="20" data-hsv="hMin">
              <span class="ilab-mono-val" data-out="hMin">20</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-hMax">H max</label>
              <input id="ilab-${uid}-hMax" class="ilab-range" type="range" min="0" max="179" value="35" data-hsv="hMax">
              <span class="ilab-mono-val" data-out="hMax">35</span>
            </div>
          </div>

          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">S 飽和度 (0–255)</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-sMin">S min</label>
              <input id="ilab-${uid}-sMin" class="ilab-range" type="range" min="0" max="255" value="110" data-hsv="sMin">
              <span class="ilab-mono-val" data-out="sMin">110</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-sMax">S max</label>
              <input id="ilab-${uid}-sMax" class="ilab-range" type="range" min="0" max="255" value="255" data-hsv="sMax">
              <span class="ilab-mono-val" data-out="sMax">255</span>
            </div>
          </div>

          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">V 明度 (0–255)</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-vMin">V min</label>
              <input id="ilab-${uid}-vMin" class="ilab-range" type="range" min="0" max="255" value="70" data-hsv="vMin">
              <span class="ilab-mono-val" data-out="vMin">70</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-vMax">V max</label>
              <input id="ilab-${uid}-vMax" class="ilab-range" type="range" min="0" max="255" value="255" data-hsv="vMax">
              <span class="ilab-mono-val" data-out="vMax">255</span>
            </div>
          </div>
        </div>

        <div class="ilab-channel-grid" data-role="rgb-sliders" hidden>
          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">R 紅 (0–255)</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-rMin">R min</label>
              <input id="ilab-${uid}-rMin" class="ilab-range" type="range" min="0" max="255" value="180" data-rgb="rMin">
              <span class="ilab-mono-val" data-out="rMin">180</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-rMax">R max</label>
              <input id="ilab-${uid}-rMax" class="ilab-range" type="range" min="0" max="255" value="255" data-rgb="rMax">
              <span class="ilab-mono-val" data-out="rMax">255</span>
            </div>
          </div>

          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">G 綠 (0–255)</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-gMin">G min</label>
              <input id="ilab-${uid}-gMin" class="ilab-range" type="range" min="0" max="255" value="160" data-rgb="gMin">
              <span class="ilab-mono-val" data-out="gMin">160</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-gMax">G max</label>
              <input id="ilab-${uid}-gMax" class="ilab-range" type="range" min="0" max="255" value="255" data-rgb="gMax">
              <span class="ilab-mono-val" data-out="gMax">255</span>
            </div>
          </div>

          <div class="ilab-channel">
            <div class="ilab-channel-head">
              <span class="ilab-channel-name">B 藍 (0–255)</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-bMin">B min</label>
              <input id="ilab-${uid}-bMin" class="ilab-range" type="range" min="0" max="255" value="0" data-rgb="bMin">
              <span class="ilab-mono-val" data-out="bMin">0</span>
            </div>
            <div class="ilab-slider-row">
              <label for="ilab-${uid}-bMax">B max</label>
              <input id="ilab-${uid}-bMax" class="ilab-range" type="range" min="0" max="255" value="110" data-rgb="bMax">
              <span class="ilab-mono-val" data-out="bMax">110</span>
            </div>
          </div>
        </div>

        <div class="ilab-bbox-bar">
          <label class="ilab-check-label" for="ilab-${uid}-bbox">
            <input id="ilab-${uid}-bbox" class="ilab-checkbox" type="checkbox" checked>
            <span>標出最大色塊外框與中心點</span>
          </label>
          <span class="ilab-bbox-info" data-role="bbox-info"></span>
        </div>
      </div>
      </div>
      </div>
    `;

    mount.appendChild(root);

    // Elements cache
    const mainCanvas = root.querySelector('.ilab-canvas');
    const mainCtx = mainCanvas.getContext('2d', { willReadFrequently: false });
    const loupeCanvas = root.querySelector('.ilab-loupe-canvas');
    const loupeCtx = loupeCanvas.getContext('2d');
    const dropzone = root.querySelector('[data-role="dropzone"]');
    const fileInput = root.querySelector('.ilab-file-input');
    const fileBadge = root.querySelector('[data-role="file-badge"]');
    const modeTipEl = root.querySelector('[data-role="mode-tip"]');
    const canvasHintEl = root.querySelector('[data-role="canvas-hint"]');
    const pickStatusEl = root.querySelector('[data-role="pick-status"]');
    const binaryPanel = root.querySelector('[data-role="binary-panel"]');
    const maskPanel = root.querySelector('[data-role="mask-panel"]');
    const hsvSlidersEl = root.querySelector('[data-role="hsv-sliders"]');
    const rgbSlidersEl = root.querySelector('[data-role="rgb-sliders"]');
    const hWrapBadge = root.querySelector('[data-role="h-wrap-badge"]');
    const bboxCheck = root.querySelector('.ilab-checkbox');
    const bboxInfoEl = root.querySelector('[data-role="bbox-info"]');

    const loupeCoordHeader = root.querySelector('[data-role="loupe-coord"]');
    const valSwatch = root.querySelector('[data-val="swatch"]');
    const valRgb = root.querySelector('[data-val="rgb"]');
    const valGray = root.querySelector('[data-val="gray"]');
    const valHsv = root.querySelector('[data-val="hsv"]');
    const valMask = root.querySelector('[data-val="mask"]');
    const maskRows = [...root.querySelectorAll('[data-mask-row]')];

    const offscreen = document.createElement('canvas');
    const offCtx = offscreen.getContext('2d');

    let rafId = 0;
    function scheduleRender() {
      if (rafId) return;
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        renderFrame();
      });
    }

    function loadCanvasSource(srcCanvas, defaultLoupe, label, sourceId) {
      const w = srcCanvas.width;
      const h = srcCanvas.height;
      const n = w * h;
      const sctx = srcCanvas.getContext('2d');
      const imgData = sctx.getImageData(0, 0, w, h);
      const px = imgData.data;

      state.w = w;
      state.h = h;
      state.sourceId = sourceId;
      state.fileName = label;
      mainCanvas.width = w;
      mainCanvas.height = h;
      // Fit inside the fixed 3:2 frame so tall images do not make the lab scroll
      mainCanvas.style.width = `${Math.min(1, (w / h) / 1.5) * 100}%`;
      offscreen.width = w;
      offscreen.height = h;

      state.srcR = new Uint8Array(n);
      state.srcG = new Uint8Array(n);
      state.srcB = new Uint8Array(n);
      state.srcGray = new Uint8Array(n);
      state.srcH = new Uint8Array(n);
      state.srcS = new Uint8Array(n);
      state.srcV = new Uint8Array(n);
      state.maskBuf = new Uint8Array(n);
      state.outImageData = mainCtx.createImageData(w, h);
      state.ccVisited = new Uint8Array(n);
      state.ccQueue = new Int32Array(n);

      for (let i = 0; i < n; i++) {
        const j = i * 4;
        const r = px[j];
        const g = px[j + 1];
        const b = px[j + 2];
        state.srcR[i] = r;
        state.srcG[i] = g;
        state.srcB[i] = b;
        state.srcGray[i] = Math.round(0.299 * r + 0.587 * g + 0.114 * b);
        const hsv = rgbToOpenCvHsv(r, g, b);
        state.srcH[i] = hsv[0];
        state.srcS[i] = hsv[1];
        state.srcV[i] = hsv[2];
      }

      state.loupeX = clamp(defaultLoupe.x, 0, w - 1);
      state.loupeY = clamp(defaultLoupe.y, 0, h - 1);
      fileBadge.textContent = label;
      fileBadge.hidden = sourceId !== 'custom'; // the pressed button already names a built-in scene
      pickStatusEl.textContent = '';

      root.querySelectorAll('[data-src]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.src === sourceId));
      });

      renderFrame();
    }

    function loadBuiltInScene(id) {
      const scene = id === 'scene2' ? buildSceneBlocksAndFruit() : buildSceneStickyNotes();
      loadCanvasSource(scene.canvas, scene.defaultLoupe, scene.label, id);
    }

    function loadUserImageFile(file, labelOverride) {
      if (!file || !file.type.startsWith('image/')) return;
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        const maxSide = 640;
        let w = img.naturalWidth || img.width;
        let h = img.naturalHeight || img.height;
        if (w > maxSide || h > maxSide) {
          const scale = maxSide / Math.max(w, h);
          w = Math.max(1, Math.round(w * scale));
          h = Math.max(1, Math.round(h * scale));
        }
        const c = document.createElement('canvas');
        c.width = w;
        c.height = h;
        const ctx = c.getContext('2d');
        // Transparent pixels would otherwise read as black
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        URL.revokeObjectURL(url);
        const name = labelOverride || file.name || '已匯入圖片';
        loadCanvasSource(c, { x: Math.floor(w / 2), y: Math.floor(h / 2) }, `${name} (${w}×${h})`, 'custom');
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        pickStatusEl.textContent = '無法讀取這個圖片檔，請換一張試試。';
        canvasHintEl.hidden = true;
      };
      img.src = url;
    }

    function syncControlUI() {
      // Mode buttons
      root.querySelectorAll('[data-mode]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.mode === state.mode));
      });

      // Mode tip & panels
      const showMaskRow = state.mode === 'binary' || state.mode === 'mask';
      maskRows.forEach(el => { el.hidden = !showMaskRow; });

      binaryPanel.hidden = state.mode !== 'binary';
      maskPanel.hidden = state.mode !== 'mask';

      if (state.mode === 'rgb') {
        modeTipEl.innerHTML = '每個像素存 <strong>R（紅）、G（綠）、B（藍）</strong> 三個 <code>0–255</code> 的數字。';
        canvasHintEl.textContent = '在圖上移動滑鼠看像素；可拖放或貼上（Ctrl+V）圖片。';
      } else if (state.mode === 'gray') {
        modeTipEl.innerHTML = '拿掉色彩，每個像素只剩 <strong>1 個亮度數字</strong>（<code>0</code> 全黑 ～ <code>255</code> 全白，中間是不同深淺的灰）。';
        canvasHintEl.textContent = '在圖上移動滑鼠看像素；可拖放或貼上（Ctrl+V）圖片。';
      } else if (state.mode === 'binary') {
        modeTipEl.innerHTML = '每個像素只准是 <strong><code>0</code>（純黑）</strong> 或 <strong><code>255</code>（純白）</strong>。符合條件變白、不符合變黑，這就是「<strong>遮罩</strong>」的概念！';
        canvasHintEl.textContent = '拉動亮度門檻滑桿，觀察哪些像素變成 255（白色）。';
      } else {
        modeTipEl.innerHTML = '試著在 <strong>RGB</strong> 與 <strong>HSV</strong> 間切換並點「找黃色」，觀察陰影裡的便利貼與木頭桌面怎麼被區分。';
        canvasHintEl.textContent = '點圖片裡的物品可自動吸色；可拖放或貼上（Ctrl+V）圖片。';
      }

      // The status takes the hint's place, so picking a color never shifts the layout
      canvasHintEl.hidden = pickStatusEl.textContent !== '';

      // Binary slider
      const threshInput = root.querySelector('[data-bind="binaryThresh"]');
      const threshOut = root.querySelector('[data-out="binaryThresh"]');
      if (threshInput) threshInput.value = String(state.binaryThresh);
      if (threshOut) threshOut.textContent = String(state.binaryThresh);

      // Filter space & display mode
      root.querySelectorAll('[data-space]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.space === state.filterSpace));
      });
      root.querySelectorAll('[data-display]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.display === state.displayMode));
      });
      root.querySelectorAll('[data-preset]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.preset === state.activePreset));
      });

      hsvSlidersEl.hidden = state.filterSpace !== 'hsv';
      rgbSlidersEl.hidden = state.filterSpace !== 'rgb';

      // Sync HSV sliders
      for (const k of ['hMin', 'hMax', 'sMin', 'sMax', 'vMin', 'vMax']) {
        const inp = root.querySelector(`[data-hsv="${k}"]`);
        const out = root.querySelector(`[data-out="${k}"]`);
        if (inp) inp.value = String(state.hsv[k]);
        if (out) out.textContent = String(state.hsv[k]);
      }
      hWrapBadge.hidden = !(state.hsv.hMin > state.hsv.hMax);

      // Sync RGB sliders
      for (const k of ['rMin', 'rMax', 'gMin', 'gMax', 'bMin', 'bMax']) {
        const inp = root.querySelector(`[data-rgb="${k}"]`);
        const out = root.querySelector(`[data-out="${k}"]`);
        if (inp) inp.value = String(state.rgb[k]);
        if (out) out.textContent = String(state.rgb[k]);
      }

      bboxCheck.checked = state.showBbox;
    }

    function computeAndDrawImage() {
      const { w, h, srcR, srcG, srcB, srcGray, srcH, srcS, srcV, maskBuf, outImageData } = state;
      if (!srcR) return;
      const n = w * h;
      const out = outImageData.data;

      if (state.mode === 'rgb') {
        for (let i = 0; i < n; i++) {
          const j = i * 4;
          out[j] = srcR[i];
          out[j + 1] = srcG[i];
          out[j + 2] = srcB[i];
          out[j + 3] = 255;
        }
      } else if (state.mode === 'gray') {
        for (let i = 0; i < n; i++) {
          const j = i * 4;
          const g = srcGray[i];
          out[j] = g;
          out[j + 1] = g;
          out[j + 2] = g;
          out[j + 3] = 255;
        }
      } else if (state.mode === 'binary') {
        const th = state.binaryThresh;
        for (let i = 0; i < n; i++) {
          const j = i * 4;
          const hit = srcGray[i] >= th ? 1 : 0;
          maskBuf[i] = hit;
          const val = hit ? 255 : 0;
          out[j] = val;
          out[j + 1] = val;
          out[j + 2] = val;
          out[j + 3] = 255;
        }
      } else {
        // Mode 4: Color Mask (RGB vs HSV)
        const disp = state.displayMode;
        if (state.filterSpace === 'hsv') {
          const { hMin, hMax, sMin, sMax, vMin, vMax } = state.hsv;
          const wrap = hMin > hMax;
          for (let i = 0; i < n; i++) {
            const hh = srcH[i];
            const ss = srcS[i];
            const vv = srcV[i];
            const hOk = wrap ? (hh >= hMin || hh <= hMax) : (hh >= hMin && hh <= hMax);
            const hit = (hOk && ss >= sMin && ss <= sMax && vv >= vMin && vv <= vMax) ? 1 : 0;
            maskBuf[i] = hit;
            const j = i * 4;
            if (disp === 'bw') {
              const val = hit ? 255 : 0;
              out[j] = val;
              out[j + 1] = val;
              out[j + 2] = val;
            } else if (hit) {
              out[j] = srcR[i];
              out[j + 1] = srcG[i];
              out[j + 2] = srcB[i];
            } else if (disp === 'black') {
              out[j] = 0;
              out[j + 1] = 0;
              out[j + 2] = 0;
            } else {
              const dg = Math.round(srcGray[i] * 0.45 + 120);
              out[j] = dg;
              out[j + 1] = dg;
              out[j + 2] = dg;
            }
            out[j + 3] = 255;
          }
        } else {
          const { rMin, rMax, gMin, gMax, bMin, bMax } = state.rgb;
          for (let i = 0; i < n; i++) {
            const rr = srcR[i];
            const gg = srcG[i];
            const bb = srcB[i];
            const hit = (rr >= rMin && rr <= rMax && gg >= gMin && gg <= gMax && bb >= bMin && bb <= bMax) ? 1 : 0;
            maskBuf[i] = hit;
            const j = i * 4;
            if (disp === 'bw') {
              const val = hit ? 255 : 0;
              out[j] = val;
              out[j + 1] = val;
              out[j + 2] = val;
            } else if (hit) {
              out[j] = rr;
              out[j + 1] = gg;
              out[j + 2] = bb;
            } else if (disp === 'black') {
              out[j] = 0;
              out[j + 1] = 0;
              out[j + 2] = 0;
            } else {
              const dg = Math.round(srcGray[i] * 0.45 + 120);
              out[j] = dg;
              out[j + 1] = dg;
              out[j + 2] = dg;
            }
            out[j + 3] = 255;
          }
        }
      }

      offCtx.putImageData(outImageData, 0, 0);
      mainCtx.drawImage(offscreen, 0, 0);

      // Connected component bounding box in Mode 4
      state.lastBbox = null;
      if (state.mode === 'mask' && state.showBbox) {
        const comp = findLargestComponent(maskBuf, w, h, state.ccVisited, state.ccQueue);
        state.lastBbox = comp;
        if (comp) {
          const bw = comp.maxX - comp.minX + 1;
          const bh = comp.maxY - comp.minY + 1;
          // Crisp green outer box
          mainCtx.save();
          mainCtx.strokeStyle = '#ffffff';
          mainCtx.lineWidth = 4;
          mainCtx.strokeRect(comp.minX + 0.5, comp.minY + 0.5, bw, bh);
          mainCtx.strokeStyle = '#16a34a';
          mainCtx.lineWidth = 2;
          mainCtx.strokeRect(comp.minX + 0.5, comp.minY + 0.5, bw, bh);

          // Red center dot
          mainCtx.fillStyle = '#dc2626';
          mainCtx.strokeStyle = '#ffffff';
          mainCtx.lineWidth = 1.5;
          mainCtx.beginPath();
          mainCtx.arc(comp.cx, comp.cy, 4.5, 0, Math.PI * 2);
          mainCtx.fill();
          mainCtx.stroke();

          // Label pill
          const text = `(${comp.cx}, ${comp.cy})・面積 ${comp.area} px`;
          mainCtx.font = '500 12px "IBM Plex Mono", ui-monospace, monospace';
          const tw = mainCtx.measureText(text).width;
          const padX = 7;
          const pillW = tw + padX * 2;
          const pillH = 20;
          const lx = clamp(comp.minX, 4, Math.max(4, w - pillW - 4));
          const ly = comp.minY >= pillH + 6 ? comp.minY - pillH - 4 : Math.min(h - pillH - 4, comp.minY + 4);
          mainCtx.fillStyle = 'rgba(23, 24, 26, 0.88)';
          mainCtx.fillRect(lx, ly, pillW, pillH);
          mainCtx.fillStyle = '#ffffff';
          mainCtx.textBaseline = 'middle';
          mainCtx.fillText(text, lx + padX, ly + pillH / 2 + 0.5);
          mainCtx.restore();

          bboxInfoEl.textContent = `(${comp.cx}, ${comp.cy})・${comp.area} px`;
        } else {
          bboxInfoEl.textContent = '沒有選中色塊';
        }
      } else {
        bboxInfoEl.textContent = '';
      }

      // Draw subtle reticle at current loupe position on main canvas
      const lx = state.loupeX;
      const ly = state.loupeY;
      mainCtx.save();
      mainCtx.strokeStyle = 'rgba(255, 255, 255, 0.9)';
      mainCtx.lineWidth = 3;
      mainCtx.strokeRect(lx - 4.5, ly - 4.5, 9, 9);
      mainCtx.strokeStyle = '#17181a';
      mainCtx.lineWidth = 1.25;
      mainCtx.strokeRect(lx - 4.5, ly - 4.5, 9, 9);
      mainCtx.restore();
    }

    function updateLoupe() {
      const { w, h, srcR, srcG, srcB, srcGray, srcH, srcS, srcV, maskBuf, outImageData, loupeX, loupeY } = state;
      if (!srcR) return;

      const cx = clamp(loupeX, 0, w - 1);
      const cy = clamp(loupeY, 0, h - 1);
      const cell = 16; // 9 * 16 = 144

      loupeCtx.imageSmoothingEnabled = false;
      loupeCtx.fillStyle = '#e2e0db';
      loupeCtx.fillRect(0, 0, 144, 144);

      const out = outImageData.data;
      for (let dy = -4; dy <= 4; dy++) {
        const sy = cy + dy;
        for (let dx = -4; dx <= 4; dx++) {
          const sx = cx + dx;
          const gx = (dx + 4) * cell;
          const gy = (dy + 4) * cell;
          if (sx >= 0 && sx < w && sy >= 0 && sy < h) {
            const j = (sy * w + sx) * 4;
            loupeCtx.fillStyle = `rgb(${out[j]}, ${out[j + 1]}, ${out[j + 2]})`;
            loupeCtx.fillRect(gx, gy, cell, cell);
          }
        }
      }

      // 9x9 grid lines
      loupeCtx.strokeStyle = 'rgba(23, 24, 26, 0.16)';
      loupeCtx.lineWidth = 1;
      loupeCtx.beginPath();
      for (let k = 1; k < 9; k++) {
        const pos = k * cell + 0.5;
        loupeCtx.moveTo(pos, 0);
        loupeCtx.lineTo(pos, 144);
        loupeCtx.moveTo(0, pos);
        loupeCtx.lineTo(144, pos);
      }
      loupeCtx.stroke();

      // Double black-and-white border on center pixel (4,4)
      const mid = 4 * cell;
      loupeCtx.strokeStyle = '#17181a';
      loupeCtx.lineWidth = 2;
      loupeCtx.strokeRect(mid + 1, mid + 1, cell - 2, cell - 2);
      loupeCtx.strokeStyle = '#ffffff';
      loupeCtx.lineWidth = 1.25;
      loupeCtx.strokeRect(mid + 2.5, mid + 2.5, cell - 5, cell - 5);

      // Update numeric readouts for center pixel
      const idx = cy * w + cx;
      const r = srcR[idx];
      const g = srcG[idx];
      const b = srcB[idx];
      const gray = srcGray[idx];
      const hh = srcH[idx];
      const ss = srcS[idx];
      const vv = srcV[idx];

      loupeCoordHeader.textContent = `(${cx}, ${cy})`;
      valSwatch.style.backgroundColor = `rgb(${r}, ${g}, ${b})`;
      valRgb.textContent = `${r}, ${g}, ${b}`;
      valGray.textContent = String(gray);
      valHsv.textContent = `${hh}, ${ss}, ${vv}`;

      if (state.mode === 'binary' || state.mode === 'mask') {
        const hit = maskBuf[idx] === 1;
        valMask.textContent = hit ? '255 (白・選中)' : '0 (黑・排除)';
      }
    }

    function renderFrame() {
      syncControlUI();
      computeAndDrawImage();
      updateLoupe();
    }

    function canvasEventToCoords(e) {
      const rect = mainCanvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return { x: state.loupeX, y: state.loupeY };
      const x = clamp(Math.floor(((e.clientX - rect.left) / rect.width) * state.w), 0, state.w - 1);
      const y = clamp(Math.floor(((e.clientY - rect.top) / rect.height) * state.h), 0, state.h - 1);
      return { x, y };
    }

    function pickColorAt(cx, cy) {
      const { w, h, srcR, srcG, srcB } = state;
      let sumR = 0, sumG = 0, sumB = 0, cnt = 0;
      for (let dy = -1; dy <= 1; dy++) {
        const sy = cy + dy;
        if (sy < 0 || sy >= h) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const sx = cx + dx;
          if (sx < 0 || sx >= w) continue;
          const i = sy * w + sx;
          sumR += srcR[i];
          sumG += srcG[i];
          sumB += srcB[i];
          cnt++;
        }
      }
      const avgR = Math.round(sumR / cnt);
      const avgG = Math.round(sumG / cnt);
      const avgB = Math.round(sumB / cnt);
      const [hh, ss, vv] = rgbToOpenCvHsv(avgR, avgG, avgB);

      state.activePreset = null;
      if (vv < 50) {
        // Near black: hue and saturation are noise, only brightness is usable
        state.hsv = { hMin: 0, hMax: 179, sMin: 0, sMax: 255, vMin: 0, vMax: vv + 25 };
      } else if (ss < 35) {
        // White / gray: hue is noise, so match low saturation and similar brightness
        state.hsv = { hMin: 0, hMax: 179, sMin: 0, sMax: ss + 25, vMin: Math.max(0, vv - 45), vMax: Math.min(255, vv + 45) };
      } else {
        // Narrow hue (hMin > hMax wraps across 0), wide brightness so the shaded part is kept
        state.hsv = {
          hMin: (hh - 8 + 180) % 180,
          hMax: (hh + 8) % 180,
          sMin: Math.max(30, ss - 65),
          sMax: 255,
          vMin: Math.max(30, Math.round(vv * 0.4)),
          vMax: 255
        };
      }

      // Also set RGB range centered on picked color for direct comparison
      state.rgb.rMin = Math.max(0, avgR - 45);
      state.rgb.rMax = Math.min(255, avgR + 45);
      state.rgb.gMin = Math.max(0, avgG - 45);
      state.rgb.gMax = Math.min(255, avgG + 45);
      state.rgb.bMin = Math.max(0, avgB - 45);
      state.rgb.bMax = Math.min(255, avgB + 45);

      if (state.filterSpace === 'hsv') {
        pickStatusEl.textContent = `已吸取 3×3 平均：HSV (${hh}, ${ss}, ${vv})`;
      } else {
        pickStatusEl.textContent = `已吸取 3×3 平均：RGB (${avgR}, ${avgG}, ${avgB})`;
      }
      scheduleRender();
    }

    // ---------- Event Listeners ----------
    root.addEventListener('pointerdown', () => {
      activeMountForPaste = handle;
    });

    root.addEventListener('click', e => {
      activeMountForPaste = handle;
      const srcBtn = e.target.closest('[data-src]');
      if (srcBtn) {
        loadBuiltInScene(srcBtn.dataset.src);
        return;
      }

      if (e.target.closest('[data-action="upload"]')) {
        fileInput.click();
        return;
      }

      const modeBtn = e.target.closest('[data-mode]');
      if (modeBtn) {
        state.mode = modeBtn.dataset.mode;
        scheduleRender();
        return;
      }

      const spaceBtn = e.target.closest('[data-space]');
      if (spaceBtn) {
        state.filterSpace = spaceBtn.dataset.space;
        scheduleRender();
        return;
      }

      const dispBtn = e.target.closest('[data-display]');
      if (dispBtn) {
        state.displayMode = dispBtn.dataset.display;
        scheduleRender();
        return;
      }

      const presetBtn = e.target.closest('[data-preset]');
      if (presetBtn) {
        const key = presetBtn.dataset.preset;
        const p = PRESETS[key];
        if (p) {
          state.activePreset = key;
          state.hsv = { ...p.hsv };
          state.rgb = { ...p.rgb };
          pickStatusEl.textContent = '';
          scheduleRender();
        }
      }
    });

    fileInput.addEventListener('change', () => {
      const f = fileInput.files && fileInput.files[0];
      if (f) loadUserImageFile(f);
      fileInput.value = '';
    });

    // Range sliders
    root.addEventListener('input', e => {
      const target = e.target;
      if (!(target instanceof HTMLInputElement)) return;

      if (target.dataset.bind === 'binaryThresh') {
        state.binaryThresh = Number(target.value);
        scheduleRender();
        return;
      }

      if (target.dataset.hsv) {
        const key = target.dataset.hsv;
        const val = Number(target.value);
        state.activePreset = null;
        state.hsv[key] = val;
        // H allows hMin > hMax (OpenCV wrap-around); S and V keep min <= max
        if (key === 'sMin' && val > state.hsv.sMax) state.hsv.sMax = val;
        if (key === 'sMax' && val < state.hsv.sMin) state.hsv.sMin = val;
        if (key === 'vMin' && val > state.hsv.vMax) state.hsv.vMax = val;
        if (key === 'vMax' && val < state.hsv.vMin) state.hsv.vMin = val;
        scheduleRender();
        return;
      }

      if (target.dataset.rgb) {
        const key = target.dataset.rgb;
        const val = Number(target.value);
        state.activePreset = null;
        state.rgb[key] = val;
        if (key === 'rMin' && val > state.rgb.rMax) state.rgb.rMax = val;
        if (key === 'rMax' && val < state.rgb.rMin) state.rgb.rMin = val;
        if (key === 'gMin' && val > state.rgb.gMax) state.rgb.gMax = val;
        if (key === 'gMax' && val < state.rgb.gMin) state.rgb.gMin = val;
        if (key === 'bMin' && val > state.rgb.bMax) state.rgb.bMax = val;
        if (key === 'bMax' && val < state.rgb.bMin) state.rgb.bMin = val;
        scheduleRender();
      }
    });

    bboxCheck.addEventListener('change', () => {
      state.showBbox = bboxCheck.checked;
      scheduleRender();
    });

    // Canvas hover + click eyedropper
    mainCanvas.addEventListener('pointermove', e => {
      const { x, y } = canvasEventToCoords(e);
      if (x !== state.loupeX || y !== state.loupeY) {
        state.loupeX = x;
        state.loupeY = y;
        scheduleRender();
      }
    });

    mainCanvas.addEventListener('click', e => {
      const { x, y } = canvasEventToCoords(e);
      state.loupeX = x;
      state.loupeY = y;
      if (state.mode === 'mask') {
        pickColorAt(x, y);
      } else {
        scheduleRender();
      }
    });

    // Drag & Drop support
    const prevent = e => {
      e.preventDefault();
      e.stopPropagation();
    };
    ['dragenter', 'dragover'].forEach(ev => {
      dropzone.addEventListener(ev, e => {
        prevent(e);
        dropzone.classList.add('is-dragover');
      });
    });
    ['dragleave', 'drop'].forEach(ev => {
      dropzone.addEventListener(ev, e => {
        prevent(e);
        dropzone.classList.remove('is-dragover');
      });
    });
    dropzone.addEventListener('drop', e => {
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) loadUserImageFile(f);
    });

    const handle = {
      state,
      loadUserImageFile,
      renderFrame,
      setMode: m => { state.mode = m; renderFrame(); },
      setFilterSpace: s => { state.filterSpace = s; renderFrame(); },
      setPreset: p => {
        if (PRESETS[p]) {
          state.activePreset = p;
          state.hsv = { ...PRESETS[p].hsv };
          state.rgb = { ...PRESETS[p].rgb };
          renderFrame();
        }
      },
      getPixelInfo: (x, y) => {
        const cx = clamp(x, 0, state.w - 1);
        const cy = clamp(y, 0, state.h - 1);
        const i = cy * state.w + cx;
        return {
          x: cx,
          y: cy,
          rgb: [state.srcR[i], state.srcG[i], state.srcB[i]],
          gray: state.srcGray[i],
          hsv: [state.srcH[i], state.srcS[i], state.srcV[i]],
          mask: state.maskBuf[i]
        };
      }
    };

    mount._ilab = handle;
    if (!activeMountForPaste) activeMountForPaste = handle;

    // Initial render
    loadBuiltInScene('scene1');
  }

  // Global Ctrl+V paste support
  document.addEventListener('paste', e => {
    if (!activeMountForPaste) return;
    const items = e.clipboardData && e.clipboardData.items;
    if (!items) return;
    for (const item of items) {
      if (item.type && item.type.startsWith('image/')) {
        const file = item.getAsFile();
        if (file) {
          activeMountForPaste.loadUserImageFile(file, '剪貼簿圖片');
          break;
        }
      }
    }
  });

  function initAll() {
    document.querySelectorAll('.ilab-mount').forEach(createLab);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAll);
  } else {
    initAll();
  }

  // Expose helper for diagnostics if needed
  window.SkillLabImageLab = { rgbToOpenCvHsv, initAll };
})();
