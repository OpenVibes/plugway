// Sock: one drawing with every face in it; CSS shows the parts that belong to the state (css/board.css).
import { s } from "./ui.js";
import { calm } from "./motion.js";

const line = (cls, d) => s("path", {
  class: cls, d, fill: "none", stroke: "#2A0810", "stroke-width": "5.5", "stroke-linecap": "round",
});

function eye(side, cx) {
  return s("g", { class: `eye ${side}` },
    s("g", { class: "open" },
      s("circle", { class: "hole", cx, cy: 43, r: 8.5 }),
      s("path", { class: "depth", d: `M${cx - 8.37} 44.5A8.5 8.5 0 1 1 ${cx + 8.37} 44.5A8.5 8.5 0 0 0 ${cx - 8.37} 44.5Z` })),
    line("shut", `M${cx - 6.25} 43H${cx + 6.25}`),
    line("cross", `M${cx - 5.5} 37.5L${cx + 5.5} 48.5M${cx + 5.5} 37.5L${cx - 5.5} 48.5`));
}

export const safeColor = (color) => (/^#[0-9a-f]{3,8}$/i.test(color ?? "") ? color : "#B9A79C");

export function sock(state, { size = 72, color = null, blinks = false } = {}) {
  const svg = s("svg", {
    class: "sock", "data-state": state, width: size, height: size, "aria-hidden": "true",
    viewBox: color ? "-9 -9 114 114" : "0 0 96 96",
  });
  if (color) svg.append(s("rect", { class: "collar", x: -5.5, y: -5.5, width: 107, height: 107, rx: 30, stroke: safeColor(color) }));
  svg.append(
    s("rect", { class: "outline", x: 6, y: 6, width: 84, height: 84, rx: 19 }),
    s("g", { class: "face" },
      s("rect", { class: "rim", x: 4, y: 4, width: 88, height: 88, rx: 21 }),
      s("rect", { class: "plate", x: 6, y: 6, width: 84, height: 81, rx: 19 }),
      eye("left", 28.5), eye("right", 67.5),
      s("g", { class: "mouth" },
        s("circle", { class: "hole", cx: 48, cy: 65, r: 11.5 }),
        s("path", { class: "depth", d: "M36.6 66.5A11.5 11.5 0 1 1 59.4 66.5A11.5 11.5 0 0 0 36.6 66.5Z" })),
      line("wave", "M31.5 65q5.5 -10 11 0t11 0t11 0"),
      s("circle", { class: "lamp-ring", cx: 76, cy: 20, r: 8.25 }),
      s("circle", { class: "lamp", cx: 76, cy: 20, r: 6 })),
  );
  if (blinks) scheduleBlink(svg);
  return svg;
}

function scheduleBlink(svg) {
  setTimeout(() => {
    if (!svg.isConnected) return;
    if (svg.dataset.state === "on" && !document.hidden && !calm()) {
      svg.classList.add("blink");
      setTimeout(() => svg.classList.remove("blink"), 140);
    }
    scheduleBlink(svg);
  }, 4000 + Math.random() * 5000);
}
