// Primitive geometry builders. Every shape has its pivot at the bottom centre (y = 0 is the ground).
// To add a primitive: add it to PRIMITIVES in core/doc.js, then add a builder here with the same params.

import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { LoftGeometry } from 'three/addons/geometries/LoftGeometry.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mannequin } from './mannequin.js';
import { blockman } from './blockman.js';
import { PERSON_HEIGHT } from '/core/doc.js';

const up = (g, y) => g.translate(0, y, 0);
// how far a model as thin as a sheet is lifted, so that it does not flicker with the ground it lies on (as the plane is)
const clear = (h) => Math.max(0, 0.003 - h);

// A rounded rectangle as n points, counter-clockwise from the bottom centre: width w, height h, bottom at y.
function roundRect(w, h, y, r, n) {
  const rr = Math.min(r || 0, w / 2, h / 2), hw = w / 2;
  const pts = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 - Math.PI / 2; // start at the bottom, go counter-clockwise
    const dx = Math.cos(a), dy = Math.sin(a);
    // superellipse-ish: walk the rounded rectangle by angle (good enough for a smooth skin)
    const t = Math.min((hw) / Math.abs(dx || 1e-9), (h / 2) / Math.abs(dy || 1e-9));
    let px = dx * t, py = dy * t;
    const cx = hw - rr, cy = h / 2 - rr;
    if (rr > 0 && Math.abs(px) > cx && Math.abs(py) > cy) {
      const sx = Math.sign(px), sy = Math.sign(py);
      const ox = sx * cx, oy = sy * cy, ang = Math.atan2(py - oy, px - ox);
      px = ox + Math.cos(ang) * rr; py = oy + Math.sin(ang) * rr;
    }
    pts.push([px, y + h / 2 + py]);
  }
  return pts;
}

export const BUILDERS = {
  box: ({ w, h, d }) => up(new THREE.BoxGeometry(w, h, d), h / 2),
  sphere: ({ r }) => up(new THREE.SphereGeometry(r, 40, 20), r),
  cylinder: ({ r, h, rTop }) => up(new THREE.CylinderGeometry(rTop ?? r, r, h, 40), h / 2),
  cone: ({ r, h }) => up(new THREE.ConeGeometry(r, h, 40), h / 2),
  pyramid: ({ w, h, d }) => new THREE.ConeGeometry(Math.SQRT1_2, 1, 4, 1).rotateY(Math.PI / 4).translate(0, 0.5, 0).scale(w, h, d),
  capsule: ({ r, h }) => up(new THREE.CapsuleGeometry(r, Math.max(0.001, h - 2 * r), 8, 24), h / 2),
  torus: ({ r, tube }) => up(new THREE.TorusGeometry(r, tube, 16, 56).rotateX(Math.PI / 2), tube),
  plane: ({ w, d }) => up(new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), 0.003),
  ramp({ w, h, d }) {
    const s = new THREE.Shape([new THREE.Vector2(0, 0), new THREE.Vector2(d, 0), new THREE.Vector2(d, h)]);
    return new THREE.ExtrudeGeometry(s, { depth: w, bevelEnabled: false }).rotateY(Math.PI / 2).translate(-w / 2, 0, d / 2);
  },
  stairs({ w, h, d, steps }) {
    const n = Math.max(1, Math.round(steps));
    const parts = [];
    for (let i = 0; i < n; i++) {
      const sh = (h * (i + 1)) / n, sd = d / n;
      parts.push(new THREE.BoxGeometry(w, sh, sd).translate(0, sh / 2, d / 2 - sd * (i + 0.5)));
    }
    return mergeGeometries(parts.map((g) => g.toNonIndexed()));
  },
  arch({ w, h, d, t }) {
    const ow = Math.max(0.05, w - 2 * t), r = ow / 2;
    const spring = Math.max(0, h - t - r); // height where the curve starts
    const s = new THREE.Shape();
    s.moveTo(-w / 2, 0); s.lineTo(-ow / 2, 0); s.lineTo(-ow / 2, spring);
    s.absarc(0, spring, r, Math.PI, 0, true);
    s.lineTo(ow / 2, 0); s.lineTo(w / 2, 0); s.lineTo(w / 2, h); s.lineTo(-w / 2, h); s.closePath();
    return new THREE.ExtrudeGeometry(s, { depth: d, bevelEnabled: false, curveSegments: 24 }).translate(0, 0, -d / 2);
  },
  // ---------- freeform shapes (High detail) ----------
  roundbox: ({ w, h, d, r }) => up(new RoundedBoxGeometry(w, h, d, 4, Math.max(0, Math.min(r, w / 2, h / 2, d / 2) - 1e-4)), h / 2),
  extrude({ pts, d, bevel, smooth }) {
    const v = pts.map(([x, y]) => new THREE.Vector2(x, y));
    const shape = new THREE.Shape();
    if (smooth) { shape.moveTo(v[0].x, v[0].y); shape.splineThru([...v.slice(1), v[0]]); } else shape.setFromPoints(v);
    const b = Math.max(0, Math.min(bevel || 0, d / 2 - 1e-4));
    const g = new THREE.ExtrudeGeometry(shape, { depth: Math.max(1e-3, d - 2 * b), curveSegments: 24, steps: 1,
      bevelEnabled: b > 0, bevelThickness: b, bevelSize: b, bevelOffset: -b, bevelSegments: 4 });
    return g.translate(0, 0, -(d - 2 * b) / 2);
  },
  lathe: ({ pts, seg }) => new THREE.LatheGeometry(pts.map(([r, y]) => new THREE.Vector2(Math.max(0, r), y)), Math.max(6, Math.round(seg || 48))),
  tube({ pts, r, closed }) {
    const curve = new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p)), !!closed, 'centripetal');
    return new THREE.TubeGeometry(curve, Math.max(16, pts.length * 16), Math.max(1e-3, r), 12, !!closed);
  },
  loft({ sections, steps, caps }) {
    const N = sections[0].pts ? sections[0].pts.length : 32;
    // each section as N points (x, y) counter-clockwise seen from +z, then smoothed along z through every section
    const ccw = (p) => (p.reduce((a, [x, y], i) => { const [x2, y2] = p[(i + 1) % p.length]; return a + x * y2 - x2 * y; }, 0) < 0 ? [...p].reverse() : p);
    const ring = (s) => ccw(s.pts ? s.pts : roundRect(s.w, s.h, s.y, s.r, N)).map(([x, y]) => new THREE.Vector3(x, y, s.z));
    const sorted = [...sections].sort((a, b) => a.z - b.z);
    const rings = sorted.map(ring);
    const k = Math.max(1, Math.round(steps || 1)), count = (rings.length - 1) * k + 1;
    const lines = rings[0].map((_, j) => new THREE.CatmullRomCurve3(rings.map((r) => r[j]), false, 'centripetal'));
    const out = [];
    for (let i = 0; i < count; i++) out.push(lines.map((c) => c.getPoint(i / (count - 1))));
    return new LoftGeometry(out, { closed: true, capStart: !!caps, capEnd: !!caps });
  },
  // A person (male, female or child), h tall standing (default: the body's usual height), facing +z. Detail
  // 'high' is the jointed artist's mannequin; 'low' is a box body with a cube head and a drawn-on face, which
  // cannot bend, so a posed person (any pose but stand, or joints set) is always the mannequin.
  person({ h, body, detail, pose, joints }) {
    const H = h ?? PERSON_HEIGHT[body] ?? PERSON_HEIGHT.male;
    const posed = (pose && pose !== 'stand') || joints;
    return (detail === 'low' && !posed ? blockman(body) : mannequin(body, pose || 'stand', joints)).clone().scale(H, H, H);
  },
  // A 3D model of the library: the plain box it fills. The viewport puts the file's own shape in its place (Viewport._model).
  model: ({ w, h, d }) => up(new THREE.BoxGeometry(w, h, d), h / 2 + clear(h)),
};

/** Reads a model's file. Its materials and pictures are never fetched: a model is drawn in its object's one colour. */
const NONE = new THREE.MeshBasicMaterial();
export const modelLoader = new GLTFLoader().register(() => ({ name: 'one colour', loadMaterial: () => Promise.resolve(NONE) }));

/** What a model's shadow is drawn with. Both its sides cast one, so its depth is pushed back by its slope: else its lit sides speckle with their own shadow. */
export const modelShadow = new THREE.MeshDepthMaterial();
modelShadow.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace('#include <logdepthbuf_fragment>', 'gl_FragDepth = gl_FragCoord.z + 3.0 * fwidth(gl_FragCoord.z);'); };

/** Whether a shape lists points that no face uses: they are not seen, and must not count in its size. */
function spare({ index, attributes }) {
  if (!index) return false;
  const used = new Uint8Array(attributes.position.count);
  for (let k = 0; k < index.count; k++) used[index.getX(k)] = 1;
  return used.includes(0);
}

/**
 * What is drawn of a model's file, as it stands at rest: { scene, box }, box as measured on its shapes. Its lights, cameras, points and
 * lines go, and so do its colours. A shape without normals gets flat ones. Throws when there is no shape in it.
 */
export function solidOf(scene) {
  const other = [], sharp = new Map();
  scene.traverse((c) => { if (c.isLight || c.isCamera || c.isPoints || c.isLine || c.isSprite) other.push(c); });
  for (const c of other) { // what hangs on it stays where it is
    const bare = new THREE.Object3D().copy(c, false);
    for (const kid of [...c.children]) bare.add(kid);
    c.parent.add(bare);
    c.removeFromParent();
  }
  scene.updateMatrixWorld(true);
  scene.traverse((c) => {
    if (!c.isMesh) return;
    const flat = !c.geometry.attributes.normal;
    if (flat || spare(c.geometry)) {
      if (!sharp.has(c.geometry)) {
        const g = c.geometry.index ? c.geometry.toNonIndexed() : c.geometry;
        if (flat) g.computeVertexNormals();
        sharp.set(c.geometry, g);
      }
      c.geometry = sharp.get(c.geometry);
    }
    for (const name of ['color', 'tangent', 'uv', 'uv1', 'uv2', 'uv3']) c.geometry.deleteAttribute(name);
    delete c.geometry.morphAttributes.color;
    if (c.isInstancedMesh) c.instanceColor = null;
    if (c.isSkinnedMesh) { c.computeBoundingBox(); c.computeBoundingSphere(); } // each copy takes them over: at rest they never change
    c.castShadow = c.receiveShadow = true;
  });
  const box = new THREE.Box3().setFromObject(scene, true), size = box.getSize(new THREE.Vector3());
  if (box.isEmpty() || !(Math.max(size.x, size.y, size.z) > 0) || !Number.isFinite(size.x + size.y + size.z)) throw new Error('there is no shape in it');
  return { scene, box };
}

/** Puts a model, measured as box, into the w h d its object fills: sized by its longest side, the middle of its underside at the object's origin. */
export function fitSolid(model, box, { w, h, d }) {
  const size = box.getSize(new THREE.Vector3()), mid = box.getCenter(new THREE.Vector3());
  const k = Math.max(w, h, d) / Math.max(size.x, size.y, size.z);
  model.scale.setScalar(k);
  model.position.set(-mid.x * k, clear(size.y * k) - box.min.y * k, -mid.z * k);
}

export function buildGeometry(type, params) {
  const b = BUILDERS[type];
  if (!b) throw new Error(`no builder for ${type}`);
  const g = b(params);
  g.computeVertexNormals();
  g.computeBoundingBox();
  return g;
}
