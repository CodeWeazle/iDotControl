"use strict";

// Own music scenes. Add an entry here and reload the page: a button appears for it in the Music tab.
//
//   name   text on the button
//   draw   called about eleven times per second with
//     pen    canvas 2D context, exactly as large as the display; keeps its picture between calls
//     sound  level   loudness from 0 to 1
//            bands   loudness of each frequency from 0 to 1, low to high, one per display column
//            beat    true when the loudness jumps
//            time    seconds since the scene started
//     size   { width, height } in pixels
//     memory an empty object that is yours, for values to keep between calls
//
// Use whole numbers and fillRect() for crisp pixels.

const SCENES = [
  {
    name: "Spectrum",
    draw(pen, sound, { width, height }, memory) {
      memory.peaks ??= new Array(width).fill(0);
      clearScreen(pen, width, height);
      sound.bands.forEach((band, x) => {
        const bar = Math.round(band * height);
        for (let y = 0; y < bar; y++) {
          pen.fillStyle = `hsl(${120 - (y / height) * 120} 100% 45%)`;
          pen.fillRect(x, height - 1 - y, 1, 1);
        }
        memory.peaks[x] = Math.max(bar, memory.peaks[x] - 1);
        pen.fillStyle = "#fff";
        if (memory.peaks[x] > 0) pen.fillRect(x, height - Math.min(height, Math.round(memory.peaks[x])), 1, 1);
      });
    },
  },
  {
    name: "Mirror",
    draw(pen, sound, { width, height }) {
      clearScreen(pen, width, height);
      for (let x = 0; x < width; x++) {
        // Low frequencies in the middle, high ones at both edges.
        const distance = Math.floor(Math.abs(x - (width - 1) / 2));
        const half = Math.round((sound.bands[distance * 2] * height) / 2);
        pen.fillStyle = `hsl(${(distance * 12 + sound.time * 40) % 360} 100% 50%)`;
        pen.fillRect(x, height / 2 - half, 1, half * 2);
      }
    },
  },
  {
    name: "Waterfall",
    draw(pen, sound, { width, height }) {
      pen.drawImage(pen.canvas, 0, 1);
      sound.bands.forEach((band, x) => {
        pen.fillStyle = `hsl(${260 - band * 260} 100% ${Math.round(band * 55)}%)`;
        pen.fillRect(x, 0, 1, 1);
      });
    },
  },
  {
    name: "Pulse",
    draw(pen, sound, { width, height }, memory) {
      memory.rings ??= [];
      if (sound.beat) memory.rings.push({ radius: 0, hue: Math.random() * 360 });
      memory.rings = memory.rings.filter((ring) => ring.radius < width);
      clearScreen(pen, width, height);
      for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
          const distance = Math.hypot(x - (width - 1) / 2, y - (height - 1) / 2);
          const ring = memory.rings.find((each) => Math.abs(each.radius - distance) < 1.2);
          if (distance < (sound.level * width) / 4) pen.fillStyle = `hsl(${(sound.time * 60) % 360} 100% 60%)`;
          else if (ring) pen.fillStyle = `hsl(${ring.hue} 100% 50%)`;
          else continue;
          pen.fillRect(x, y, 1, 1);
        }
      }
      for (const ring of memory.rings) ring.radius += 1.5;
    },
  },
];

function clearScreen(pen, width, height) {
  pen.fillStyle = "#000";
  pen.fillRect(0, 0, width, height);
}
