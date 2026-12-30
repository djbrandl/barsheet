// Object: what is selected, by its name, what it stands for, its size, its colour and where it stands.

import { h, row, text, number, affix, color } from '../ui/kit.js';
import { PRIMITIVES, PERSON_HEIGHT } from '/core/doc.js';

const SIZE = { w: 'Width', h: 'Height', d: 'Depth', r: 'Radius', tube: 'Tube' };

export default {
  id: 'object',
  title: 'Object',
  mount(body, ctx) {
    const panel = body.parentNode;
    const send = (o, patch) => ctx.op({ op: 'update', id: o.id, ...patch }).catch(() => {});
    let drawn = null;
    const paint = () => {
      const o = ctx.selected();
      panel.hidden = !o;
      const now = o && JSON.stringify(o);
      if (now === drawn || body.contains(document.activeElement) && document.activeElement.matches('input[type=text]') && drawn && o && JSON.parse(drawn).id === o.id) return;
      drawn = now;
      if (!o) return body.replaceChildren();
      const cast = o.note?.startsWith('cast:');
      const metres = (value, onChange, title, min) => affix(number({ value, step: 0.05, min, precision: 2, width: 40, title, onChange }), 'm');
      const sizes = PRIMITIVES[o.type].size.filter((k) => SIZE[k]).map((k) => row(SIZE[k], metres(o.params[k] ?? PERSON_HEIGHT[o.params.body], (v) => send(o, { [k]: v }), SIZE[k], 0.01)));
      const place = (i, v) => send(o, { position: o.position.map((x, j) => (i === j ? v : x)) });
      body.replaceChildren(
        row('Name', cast ? h('span.cc-label', {}, o.name) : text({ value: o.name, onChange: (v) => v.trim() && send(o, { name: v.trim() }) })),
        ...(cast ? [] : [row('Stands for', text({ value: o.note || '', placeholder: 'the bar, a parked car', onChange: (v) => send(o, { note: v.trim() }) }))]),
        ...sizes,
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
