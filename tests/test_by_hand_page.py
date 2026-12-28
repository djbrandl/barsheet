"""The dialog that takes an H3 run into ComfyUI and brings its video back, run in node against a stand-in page and desk."""
from __future__ import annotations

from test_find import NODE
from test_review_page import played

HAND = """
  globalThis.window = globalThis.window || {}; const heard = {};
  window.addEventListener = (n, f) => { heard[n] = f; }; window.removeEventListener = (n) => { delete heard[n]; };
  body.appendChild(Object.assign(new Node('div'), {}));
  const job = { id: 'j1', scene: 's01', takes: [] };
  const video = { name: 'clip_00001-audio.mp4', bytes: 2048, at: 1798000000 };
  const { openByHand } = await import('./js/byhand.js');
  let came = 0;
  const open = () => openByHand(ctx, job, () => { came += 1; });
"""


@NODE
def test_it_says_where_the_workflow_is_and_starts_nothing(tmp_path):
    text, calls = played(tmp_path, HAND + """
  desk = { '/comfy/found': { videos: [] }, '/comfy/export': { folder: ['barsheet', 'The Dog'], name: 'Scene 1, Run 1', pictures: 1 } };
  open(); await wait(60);
  await press('Put it in ComfyUI');
  out([page(), calls]);""")
    assert "barsheet / The Dog / Scene 1, Run 1" in text and "Nothing is running." in text
    assert calls == [["/comfy/found", {"job": "j1"}], ["/comfy/export", {"job": "j1"}]]


@NODE
def test_a_found_video_comes_in_with_one_press_and_its_changed_prompt_is_offered(tmp_path):
    listed, after, came, brought, refused, seen = played(tmp_path, HAND + """
  let there = [];
  desk = { '/comfy/found': () => ({ videos: there }), '/comfy/bring': { take: 2, prompt: 'Other words.', known: true } };
  const box = open(); await wait(60);
  there = [video]; await heard.focus(); await wait(60);
  const listed = page();
  there = []; await press('Bring it in');
  const after = page(); const brought = calls.filter((c) => c[0] === '/comfy/bring');
  desk['/comfy/bring'] = { status: 409, error: 'That video is not there any more, or is a take already.' };
  there = [video]; await heard.focus(); await wait(60); await press('Bring it in');
  const refused = page();
  box.close(); out([listed, after, came, brought, refused, Object.keys(heard)]);""")
    assert "clip_00001-audio.mp4" in listed
    assert "It is Version 2 of this take." in after and "Use the changed prompt" in after and "Other words." in after
    assert came == 1 and brought == [["/comfy/bring", {"job": "j1", "name": "clip_00001-audio.mp4"}]]
    assert "is a take already" in refused and seen == []
