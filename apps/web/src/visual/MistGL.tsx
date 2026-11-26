import { useEffect, useRef } from "react";
import type { LandscapeTone } from "./prefs";

const VS = `
attribute vec2 a;
void main(){ gl_Position = vec4(a, 0.0, 1.0); }
`;

const FS = `
precision highp float;
uniform float uT;
uniform vec2 uR;
uniform vec2 uM;
uniform float uA;
void main(){
  vec2 uv = gl_FragCoord.xy / uR;
  float n = fract(sin(dot(uv * 1.7, vec2(12.9898, 78.233))) * 43758.5453);
  float grain = fract(sin(dot(uv * uR * 0.35, vec2(91.7, 13.3))) * 23421.631);
  float mist = 0.10 * sin(uv.x * 2.4 + uT * 0.11) + 0.08 * sin(uv.y * 6.0 - uT * 0.07);
  float ridge = smoothstep(0.72, 0.28, uv.y + 0.08 * sin(uv.x * 3.1 + 0.4));
  vec3 jade = vec3(0.48, 0.62, 0.54);
  vec3 paper = vec3(0.93, 0.91, 0.84);
  vec3 col = mix(paper, jade, ridge * 0.55 + mist);
  float light = uA * 0.22 / (0.18 + distance(uv, uM) * 3.4);
  col += vec3(0.78, 0.86, 0.74) * light;
  col += (grain - 0.5) * 0.045;
  col += n * 0.02;
  gl_FragColor = vec4(col, 0.42 + ridge * 0.12);
}
`;

function compile(gl: WebGLRenderingContext, type: number, src: string) {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, src);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

type MistGLProps = {
  tone: LandscapeTone;
  enabled: boolean;
  reduce: boolean;
};

export function MistGL({ tone, enabled, reduce }: MistGLProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  const mouse = useRef({ x: 0.62, y: 0.38 });

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || !enabled || tone === "still") return;
    const gl = canvas.getContext("webgl", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (!gl) return;
    const vs = compile(gl, gl.VERTEX_SHADER, VS);
    const fs = compile(gl, gl.FRAGMENT_SHADER, FS);
    if (!vs || !fs) return;
    const program = gl.createProgram();
    if (!program) return;
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
    gl.useProgram(program);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(program, "a");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const uT = gl.getUniformLocation(program, "uT");
    const uR = gl.getUniformLocation(program, "uR");
    const uM = gl.getUniformLocation(program, "uM");
    const uA = gl.getUniformLocation(program, "uA");
    let frame = 0;
    let sized = "";
    const alpha = tone === "immersive" ? 1 : 0.55;
    const onMove = (event: PointerEvent) => {
      mouse.current = { x: event.clientX / window.innerWidth, y: 1 - event.clientY / window.innerHeight };
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    const draw = (time: number) => {
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      const next = `${w}x${h}x${ratio}`;
      if (next !== sized) {
        sized = next;
        canvas.width = Math.max(1, Math.floor(w * ratio));
        canvas.height = Math.max(1, Math.floor(h * ratio));
        gl.viewport(0, 0, canvas.width, canvas.height);
      }
      gl.disable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1f(uT, reduce ? 0 : time * 0.001);
      gl.uniform2f(uR, canvas.width, canvas.height);
      gl.uniform2f(uM, mouse.current.x, mouse.current.y);
      gl.uniform1f(uA, alpha);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      if (!reduce) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      gl.deleteBuffer(buf);
      gl.deleteProgram(program);
      gl.deleteShader(vs);
      gl.deleteShader(fs);
      const lose = gl.getExtension("WEBGL_lose_context");
      lose?.loseContext();
    };
  }, [enabled, reduce, tone]);

  if (!enabled || tone === "still") return null;
  return <canvas ref={ref} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true" />;
}
