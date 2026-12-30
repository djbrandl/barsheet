// Add: the scene's own people, each a block of their height in their guide colour, then plain shapes for the set. What is added
// stands where the camera aims. A 3D model is one of the library's, or a .glb file that goes into the library on its way in (../desk.js).

import { h, row, button, select, toggle } from '../ui/kit.js';
import { modelsOf } from '/core/doc.js';
import { addModel, REST } from '../desk.js';

const SHAPES = [['box', 'Box'], ['cylinder', 'Cylinder'], ['plane', 'Floor'], ['ramp', 'Ramp'], ['stairs', 'Stairs'], ['arch', 'Arch'], ['sphere', 'Ball'], ['cone', 'Cone'], ['person', 'Someone Else']];

export default {
  id: 'add',
  title: 'Add',
  mount(body, ctx) {
    const at = () => ctx.viewport.focusPoint().toArray().map((v) => +v.toFixed(3));
    const put = async (op) => { const [r] = await ctx.op({ op: 'add', position: at(), ...op }); ctx.set({ selection: r.id }); };
    const people = h('div.bs-people');
    const shape = select({ options: SHAPES.map(([value, label]) => ({ value, label })), value: 'box', title: 'A plain shape for the set' });
    const colours = toggle({ value: ctx.state.colours, title: 'Each thing in its own colour. Off: all grey, to judge the shapes. The guide is always made in colour.', onChange: (v) => ctx.set({ colours: v }) });
    const model = select({ options: [], title: 'A 3D model of the library' });
    const addOne = button({ label: 'Add', icon: 'plus', onClick: () => put({ type: 'model', file: model.value, color: REST }).catch(() => {}) });
    const picker = h('input', { type: 'file', accept: '.glb', hidden: true, onChange: () => {
      const file = picker.files[0];
      picker.value = '';
      if (file) addModel(file, { position: at() });
    } });
    const fromFile = button({ label: 'From a File', title: 'A .glb file goes into the library and into this scene', onClick: () => picker.click() });
    const models = row('3D model', model, addOne);
    let listed = null;
    const list = (doc) => {
      const all = modelsOf(doc), now = JSON.stringify(all.map((m) => [m.file, m.name]));
      if (now === listed) return;
      listed = now;
      const chosen = all.some((m) => m.file === model.value) ? model.value : all[0]?.file;
      model.replaceChildren(...all.map((m) => h('option', { value: m.file }, m.name)));
      model.value = chosen || '';
      models.hidden = !all.length;
    };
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
    body.append(people, row('Shape', shape, button({ label: 'Add', icon: 'plus', onClick: () => put({ type: shape.value, color: REST }).catch(() => {}) })), models, row('Model file', fromFile), picker, row('Colours', colours));
    const follow = (doc) => { paint(doc); list(doc); };
    follow(ctx.doc());
    const offs = [ctx.on('doc', follow), ctx.on('adding', (on) => { fromFile.disabled = on; })];
    return () => offs.forEach((f) => f());
  },
};
