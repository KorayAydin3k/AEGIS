// A field of dots on the graphics processor. Every dot stands for a fixed published unit; the caller decides where it belongs.
// Without WebGL2 this returns null and the page keeps its SVG and tables.
const vertex = `#version 300 es
layout(location=0) in vec4 start;
layout(location=1) in vec4 goal;
layout(location=2) in vec4 about;
uniform vec2 size;
uniform vec4 camera;
uniform vec3 tones[8];
uniform vec3 ground, gold;
uniform vec4 marked;
uniform float part, ratio, stream, depth;
out vec3 tint;
out float solid;
void main() {
  float u = clamp(part * 1.45 - about.w * .45, 0., 1.), e = u * u * (3. - 2. * u);
  vec4 p = mix(start, goal, e);
  if (stream > .5) p.x = mix(start.x, goal.x, 1.5 * u - 1.5 * u * u + u * u * u);
  vec3 q = vec3(p.xy - size * .5, p.z);
  float a = cos(camera.x), b = sin(camera.x), c = cos(camera.y), d = sin(camera.y);
  q = vec3(q.x * a + q.z * b, q.y, q.z * a - q.x * b);
  q = vec3(q.x, q.y * c + q.z * d, q.z * c - q.y * d);
  float near = 1. / (1. - q.z * camera.z);
  gl_Position = vec4(q.x * near * 2. / size.x, -q.y * near * 2. / size.y, -q.z / 3000., 1.);
  gl_PointSize = p.w * near * ratio;
  if (p.w < .05) gl_Position = vec4(2., 2., 2., 1.);
  vec3 tone = tones[int(about.x)];
  bool aside = (marked.x >= 0. && about.y != marked.x) || (marked.y >= 0. && about.z != marked.y);
  if (depth > .5 && marked.z >= 0. && about.y == marked.z && about.z == marked.w) tone = gold;
  else if (aside) tone = mix(ground, tone, .3);
  tint = tone;
  solid = depth;
}`;
const fragment = `#version 300 es
precision mediump float;
in vec3 tint;
in float solid;
out vec4 color;
void main() {
  vec2 p = gl_PointCoord * 2. - 1.;
  float r = length(p), edge = fwidth(r), a = 1. - smoothstep(1. - edge * 1.5, 1., r);
  if (a < .04) discard;
  color = vec4(tint * (solid > .5 ? mix(1., .62, smoothstep(.1, 1., r + p.y * .35)) : 1.), 1.) * a;
}`;
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden;
const smooth = t => t * t * (3 - 2 * t);

export function cloud(canvas, count, {tones, onFrame = () => {}, onLost = () => {}}) {
  const gl = canvas.getContext("webgl2", {antialias: false, premultipliedAlpha: true, powerPreference: "low-power"});
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  const at = Object.fromEntries(["size", "camera", "tones", "ground", "gold", "marked", "part", "ratio", "stream", "depth"].map(name => [name, gl.getUniformLocation(program, name)]));
  const start = new Float32Array(count * 4), goal = new Float32Array(count * 4), about = new Float32Array(count * 4);
  const buffers = [start, goal, about].map((data, i) => {
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 0, 0);
    return buffer;
  });
  const send = i => { gl.bindBuffer(gl.ARRAY_BUFFER, buffers[i]); gl.bufferSubData(gl.ARRAY_BUFFER, 0, [start, goal, about][i]); };
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  // Colours come from the style sheet, so the drawing and the page always match.
  const pen = document.createElement("canvas").getContext("2d", {willReadFrequently: true}), css = getComputedStyle(canvas);
  const rgb = name => {
    pen.fillStyle = css.getPropertyValue(name).trim();
    pen.fillRect(0, 0, 1, 1);
    return [...pen.getImageData(0, 0, 1, 1).data].slice(0, 3).map(value => value / 255);
  };
  gl.uniform3fv(at.tones, tones.flatMap(rgb));
  gl.uniform3fv(at.ground, rgb("--surface"));
  gl.uniform3fv(at.gold, rgb("--gold"));
  let width = 0, height = 0, ratio = 1, part = 1, began = 0, duration = 1, stream = 0, deep = 0, frame = 0, seen = true, gone = false;
  let camera = [0, 0, 0], leave = camera, arrive = camera, marked = [-1, -1, -1, -1];
  function draw() {
    if (gone || !width) return;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl[deep ? "enable" : "disable"](gl.DEPTH_TEST);
    gl.uniform2f(at.size, width, height);
    gl.uniform4f(at.camera, ...camera, 0);
    gl.uniform4f(at.marked, ...marked);
    gl.uniform1f(at.part, part);
    gl.uniform1f(at.ratio, ratio);
    gl.uniform1f(at.stream, stream);
    gl.uniform1f(at.depth, deep);
    gl.drawArrays(gl.POINTS, 0, count);
    onFrame();
  }
  function run(now) {
    frame = 0;
    if (part < 1) part = still() || !seen ? 1 : Math.min(1, Math.max(0, (now - began) / duration));
    camera = part === 1 ? arrive : leave.map((value, i) => value + (arrive[i] - value) * smooth(part));
    draw();
    if (part < 1) ask();
  }
  function ask() { frame ||= requestAnimationFrame(run); }
  new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; if (seen) ask(); }).observe(canvas);
  canvas.addEventListener("webglcontextlost", () => { gone = true; cancelAnimationFrame(frame); onLost(); });
  return {
    size(wide, tall) {
      width = wide; height = tall; ratio = Math.min(2, devicePixelRatio || 1);
      canvas.width = Math.round(wide * ratio);
      canvas.height = Math.round(tall * ratio);
    },
    // fill(goal, about) writes the new places. keep(i) tells which dots change at once instead of travelling.
    move(fill, {time = 900, from = null, keep = null, flow = false, view = [0, 0, 0], solid = false} = {}) {
      if (part < 1) for (let i = 0; i < count; i++) {
        const u = Math.min(1, Math.max(0, part * 1.45 - about[i * 4 + 3] * .45)), e = smooth(u);
        for (let k = 0; k < 4; k++) start[i * 4 + k] += (goal[i * 4 + k] - start[i * 4 + k]) * e;
      } else start.set(goal);
      fill(goal, about);
      if (from) from(start);
      if (keep) for (let i = 0; i < count; i++) if (keep(i)) start.set(goal.subarray(i * 4, i * 4 + 4), i * 4);
      stream = flow ? 1 : 0;
      deep = solid ? 1 : 0;
      leave = camera;
      arrive = view;
      duration = time;
      began = performance.now();
      part = time && !still() && seen ? 0 : 1;
      if (part === 1) camera = arrive;
      send(0); send(1); send(2);
      cancelAnimationFrame(frame);
      frame = 0;
      draw();
      if (part < 1) ask();
    },
    turn(view) { camera = leave = arrive = view; ask(); },
    mark(next) { marked = next; ask(); },
    // The same projection as in the shader, for labels and for finding a column under the pointer.
    project(x, y, z) {
      const [yaw, pitch, lens] = camera, px = x - width / 2, py = y - height / 2;
      const a = Math.cos(yaw), b = Math.sin(yaw), c = Math.cos(pitch), d = Math.sin(pitch);
      const qx = px * a + z * b, qz = z * a - px * b, near = 1 / (1 - (qz * c - py * d) * lens);
      return [width / 2 + qx * near, height / 2 + (py * c + qz * d) * near, qz * c - py * d];
    },
    get camera() { return camera; },
    get busy() { return part < 1; }
  };
}
