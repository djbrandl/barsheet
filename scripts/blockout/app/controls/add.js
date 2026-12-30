// Add: the scene's own people, each a block of their height in their guide colour, then plain shapes for the set. What is added
// stands where the camera aims.

import { h, row, button, select, toggle } from '../ui/kit.js';

const SHAPES = [['box', 'Box'], ['cylinder', 'Cylinder'], ['plane', 'Floor'], ['ramp', 'Ramp'], ['stairs', 'Stairs'], ['arch', 'Arch'], ['sphere', 'Ball'], ['cone', 'Cone'], ['person', 'Someone Else']];
const REST = '#c9c4b8';

export default {
  id: 'add',
  title: 'Add',
  mount(body, ctx) {
    const at = () => ctx.viewport.focusPoint().toArray().map((v) => +v.toFixed(3));
    const put = async (op) => { const [r] = await ctx.op({ op: 'add', position: at(), ...op }); ctx.set({ selection: r.id }); };
    const people = h('div.bs-people');
    const shape = select({ options: SHAPES.map(([value, label]) => ({ value, label })), value: 'box', title: 'A plain shape for the set' });
    const colours = toggle({ value: ctx.state.colours, title: 'Each thing in its own colour. Off: all grey, to judge the shapes. The guide is always made in colour.', onChange: (v) => ctx.set({ colours: v }) });
    let drawn = '';
    const paint = (doc) => {
      const cast = doc.controls.barsheet?.cast || [], here = new Map(doc.objects.filter((o) => o.note).map((o) => [o.note, o.id]));
      const now = JSON.stringify([cast, [...here]]);
      if (now === drawn) return;
      drawn = now;
      people.replaceChildren(...cast.map((c) => {
        const id = here.get(`cast:${c.name}`);
        const b = button({ label: c.name, icon: id ? 'aim' : 'plus', title: id ? `Select ${c.name}` : `Put ${c.name} in, ${c.height ? `${c.height} m tall` : 'at a usual height'}`,
          onClick: () => (id ? ctx.set({ selection: id }) : put({ type: 'person', name: c.name, h: c.height || undefined, color: c.colour || REST, note: `cast:${c.name}` }).catch(() => {})) });
        b.prepend(h('span.bs-dot', { style: { background: c.colour || REST } }));
        return b;
      }));
      people.hidden = !cast.length;
    };
    body.append(people, row('Shape', shape, button({ label: 'Add', icon: 'plus', onClick: () => put({ type: shape.value, color: REST }).catch(() => {}) })), row('Colours', colours));
    paint(ctx.doc());
    return ctx.on('doc', paint);
  },
};
