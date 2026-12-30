// Object: what is selected, by its name, what it stands for, its shape, its size, its colour and where it stands.

import { h, row, text, number, affix, color, select } from '../ui/kit.js';
import { PRIMITIVES, PERSON_HEIGHT, modelsOf } from '/core/doc.js';

const SIZE = { w: 'Width', h: 'Height', d: 'Depth', r: 'Radius', tube: 'Tube' };

export default {
  id: 'object',
  title: 'Object',
  mount(body, ctx) {
    const panel = body.parentNode;
    const send = (o, patch) => ctx.op({ op: 'update', id: o.id, ...patch }).catch(() => {});
    // a thing of the set is a plain block or one of the library's 3D models
    const shape = (o) => {
      const model = o.type === 'model', all = modelsOf(ctx.doc());
      if (o.type === 'person' || !model && !all.length) return [];
      const options = [{ value: '', label: 'A plain block' }, ...all.map((m) => ({ value: m.file, label: m.name }))];
      if (model && !all.some((m) => m.file === o.params.file)) options.push({ value: o.params.file, label: `${o.name} (not in the library)` });
      return [row('Shape', select({ options, value: model ? o.params.file : '', onChange: (file) => {
        if (file) send(o, { type: 'model', file });
        else if (model) send(o, { type: 'box' });
      } }))];
    };
    let drawn = null, sizes = [];
    const paint = () => {
      const o = ctx.selected();
      panel.hidden = !o;
      const now = o && JSON.stringify([o, o.type === 'person' ? [] : modelsOf(ctx.doc()).map((m) => [m.file, m.name])]);
      if (now === drawn) return;
      if (body.contains(document.activeElement) && document.activeElement.matches('input[type=text]') && drawn && o && JSON.parse(drawn)[0].id === o.id) {
        // nothing is redrawn under a field that is typed in, but a side that moved with another must not keep its old number: leaving it would send that back
        for (const s of sizes) if (o.params[s.k] !== s.v) { s.v = o.params[s.k]; s.field.set(s.v); s.field.value = String(+s.v.toFixed(2)); }
        return;
      }
      drawn = now;
      if (!o) return body.replaceChildren();
      const cast = o.note?.startsWith('cast:');
      sizes = PRIMITIVES[o.type].size.filter((k) => SIZE[k]).map((k) => ({ k, v: o.params[k], field: number({ value: o.params[k] ?? PERSON_HEIGHT[o.params.body], step: 0.05, min: 0.01, precision: 2, width: 40, title: SIZE[k], onChange: (v) => send(o, { [k]: v }) }) }));
      const place = (i, v) => send(o, { position: o.position.map((x, j) => (i === j ? v : x)) });
      body.replaceChildren(
        row('Name', cast ? h('span.cc-label', {}, o.name) : text({ value: o.name, onChange: (v) => v.trim() && send(o, { name: v.trim() }) })),
        ...(cast ? [] : [row('Stands for', text({ value: o.note || '', placeholder: 'the bar, a parked car', onChange: (v) => send(o, { note: v.trim() }) }))]),
        ...shape(o),
        ...sizes.map((s) => row(SIZE[s.k], affix(s.field, 'm'))),
        row('Colour', color({ value: o.color, onChange: (v) => send(o, { color: v }) })),
        // something that moves is placed by its keys, on the timeline
        ...(o.anim?.length ? [h('p.bs-note', {}, `It moves: ${o.anim.length} ${o.anim.length === 1 ? "key" : "keys"}. Go to a moment and drag it to change where it is then.`)]
          : [row('Place', ...['x', 'y', 'z'].map((k, i) => number({ value: o.position[i], step: 0.05, precision: 2, width: 44, title: { x: 'Left and right', y: 'Up and down', z: 'Near and far' }[k], onChange: (v) => place(i, v) }))),
            row('Turned', affix(number({ value: o.rotation[1], step: 1, precision: 0, width: 40, title: 'Turned on the spot, in degrees', onChange: (v) => send(o, { rotation: [o.rotation[0], v, o.rotation[2]] }) }), '°'))]),
      );
    };
    paint();
    const offs = [ctx.on('doc', paint), ctx.on('state', (c) => { if (c.selection) paint(); })];
    return () => offs.forEach((f) => f());
  },
};
