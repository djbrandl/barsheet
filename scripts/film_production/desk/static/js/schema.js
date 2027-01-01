// Written by `python -m film_production.core.kinds` from scripts/film_production/core/kinds.py: change it there.
export const KINDS = {
 "world": {
  "word": "World",
  "plural": "Worlds",
  "icon": "world",
  "of": null
 },
 "film": {
  "word": "Film",
  "plural": "Films",
  "icon": "film",
  "of": "world"
 },
 "scene": {
  "word": "Scene",
  "plural": "Scenes",
  "icon": "scene",
  "of": "film"
 },
 "beat": {
  "word": "Beat",
  "plural": "Beats",
  "icon": "beat",
  "of": "scene"
 },
 "shot": {
  "word": "Shot",
  "plural": "Shots",
  "icon": "shot",
  "of": "scene"
 },
 "job": {
  "word": "Take",
  "plural": "Takes",
  "icon": "run",
  "of": "scene"
 },
 "take": {
  "word": "Version",
  "plural": "Versions",
  "icon": "take",
  "of": "job"
 },
 "cut": {
  "word": "Cut",
  "plural": "Cuts",
  "icon": "cut",
  "of": "film"
 },
 "piece": {
  "word": "Piece",
  "plural": "Pieces",
  "icon": "take",
  "of": "cut"
 },
 "line": {
  "word": "Line",
  "plural": "Lines",
  "icon": "lines",
  "of": "scene"
 },
 "audio": {
  "word": "Sound",
  "plural": "Sounds",
  "icon": "speaker",
  "of": "scene"
 },
 "cast": {
  "word": "Character",
  "plural": "Characters",
  "icon": "cast",
  "of": "world"
 },
 "location": {
  "word": "Place",
  "plural": "Places",
  "icon": "place",
  "of": "world"
 },
 "prop": {
  "word": "Prop",
  "plural": "Props",
  "icon": "prop",
  "of": "world"
 },
 "guise": {
  "word": "Look",
  "plural": "Looks",
  "icon": "look",
  "of": "cast"
 },
 "library": {
  "word": "Picture",
  "plural": "Pictures",
  "icon": "picture",
  "of": "world"
 },
 "style": {
  "word": "Style",
  "plural": "Styles",
  "icon": "style",
  "of": "world"
 },
 "look": {
  "word": "Recipe",
  "plural": "Recipes",
  "icon": "look",
  "of": "world"
 },
 "lock": {
  "word": "Fixed words",
  "plural": "Fixed words",
  "icon": "lock",
  "of": "world"
 },
 "voice": {
  "word": "Voice",
  "plural": "Voices",
  "icon": "voice",
  "of": "cast"
 },
 "recording": {
  "word": "Recording",
  "plural": "Recordings",
  "icon": "wave",
  "of": "world"
 },
 "model": {
  "word": "3D model",
  "plural": "3D models",
  "icon": "blockout",
  "of": "world"
 },
 "flag": {
  "word": "Reminder",
  "plural": "Reminders",
  "icon": "flag",
  "of": null
 },
 "story": {
  "word": "Idea",
  "plural": "Ideas",
  "icon": "idea",
  "of": "film"
 },
 "script": {
  "word": "Script",
  "plural": "Scripts",
  "icon": "script",
  "of": "film"
 },
 "song": {
  "word": "Song brief",
  "plural": "Song briefs",
  "icon": "song",
  "of": "film"
 },
 "prompt": {
  "word": "Prompt",
  "plural": "Prompts",
  "icon": "prompt",
  "of": "job"
 },
 "beats": {
  "word": "Beat list",
  "plural": "Beat lists",
  "icon": "beat",
  "of": "scene"
 },
 "plan": {
  "word": "Shot plan",
  "plural": "Shot plans",
  "icon": "list",
  "of": "scene"
 },
 "stills": {
  "word": "Stills",
  "plural": "Stills",
  "icon": "library",
  "of": "scene"
 },
 "previs": {
  "word": "Pre-vis",
  "plural": "Pre-vis",
  "icon": "storyboard",
  "of": "scene"
 },
 "blockout": {
  "word": "Blockout",
  "plural": "Blockouts",
  "icon": "package",
  "of": "scene"
 }
};
export const MARKS = {
 "you": "Waits for you",
 "going": "Being made now",
 "failed": "Failed, or its file is missing",
 "done": "There, or in use",
 "ready": "Begun, or ready for what comes next",
 "none": "Not there yet",
 "off": "Set aside, or not in use"
};
export const NOTE_FOR = {
 "blockout": "Blockout",
 "prompt": "Video prompt",
 "story": "Story"
};
export const TRACKS = {
 "depth": {
  "label": "Depth",
  "help": "How near everything is. No faces, clothes or colours."
 },
 "skeleton": {
  "label": "Skeleton",
  "help": "Each person's limbs as lines. No hands or feet, no set."
 },
 "motion": {
  "label": "Motion Track",
  "help": "Dots that follow what moves, each with a short tail."
 },
 "raw": {
  "label": "The Clip Itself",
  "help": "The model sees everything in it."
 }
};
export const STATES = {
 "film": {
  "open": {
   "words": "in progress",
   "mark": "ready"
  },
  "finished": {
   "words": "finished",
   "mark": "done"
  }
 },
 "scene": {
  "going": {
   "words": "being made",
   "mark": "going"
  },
  "failed": {
   "words": "a take failed",
   "mark": "failed"
  },
  "waits": {
   "words": "waits for you",
   "mark": "you"
  },
  "no_beats": {
   "words": "no beats yet",
   "mark": "none"
  },
  "no_shots": {
   "words": "no shots yet",
   "mark": "none"
  },
  "open": {
   "words": "in progress",
   "mark": "ready"
  },
  "in_cut": {
   "words": "in the cut",
   "mark": "done"
  },
  "parked": {
   "words": "Parked, not in the film",
   "mark": "off"
  }
 },
 "beat": {
  "no_shot": {
   "words": "no shot yet",
   "mark": "none"
  },
  "has_shot": {
   "words": "has a shot",
   "mark": "ready"
  }
 },
 "shot": {
  "waits": {
   "words": "a video to review",
   "mark": "you"
  },
  "in_cut": {
   "words": "in the cut",
   "mark": "done"
  },
  "left_out": {
   "words": "left out of the cut",
   "mark": "off"
  },
  "has_run": {
   "words": "has a take",
   "mark": "ready"
  },
  "no_run": {
   "words": "no take yet",
   "mark": "none"
  }
 },
 "job": {
  "archived": {
   "words": "Archived",
   "mark": "off"
  },
  "going": {
   "words": "generating",
   "mark": "going"
  },
  "no_answer": {
   "words": "sent, no answer yet",
   "mark": "you"
  },
  "unfetched": {
   "words": "paid, not here yet",
   "mark": "you"
  },
  "failed": {
   "words": "failed",
   "mark": "failed"
  },
  "queued": {
   "words": "queued",
   "mark": "going"
  },
  "waits": {
   "words": "Draft, a video to review",
   "mark": "you"
  },
  "replaced": {
   "words": "replaced",
   "mark": "off"
  },
  "in_cut": {
   "words": "Final",
   "mark": "done"
  },
  "part": {
   "words": "Final in part",
   "mark": "ready"
  },
  "none_picked": {
   "words": "Draft",
   "mark": "ready"
  },
  "rehearsal": {
   "words": "rehearsed",
   "mark": "off"
  },
  "ready": {
   "words": "Draft",
   "mark": "ready"
  },
  "no_prompt": {
   "words": "Draft, no prompt yet",
   "mark": "none"
  },
  "no_video": {
   "words": "Draft, no video yet",
   "mark": "none"
  }
 },
 "take": {
  "failed": {
   "words": "failed",
   "mark": "failed"
  },
  "in_cut": {
   "words": "Final",
   "mark": "done"
  },
  "not_shown": {
   "words": "Final, but another shows",
   "mark": "off"
  },
  "was_in_cut": {
   "words": "was final",
   "mark": "off"
  },
  "aside": {
   "words": "set aside",
   "mark": "off"
  },
  "waits": {
   "words": "to review",
   "mark": "you"
  },
  "not_picked": {
   "words": "previous",
   "mark": "off"
  },
  "rehearsal": {
   "words": "a rehearsal",
   "mark": "off"
  }
 },
 "cut": {
  "finished": {
   "words": "finished",
   "mark": "done"
  },
  "in_use": {
   "words": "in use",
   "mark": "done"
  },
  "not_in_use": {
   "words": "not in use",
   "mark": "off"
  }
 },
 "line": {
  "recorded": {
   "words": "recorded",
   "mark": "done",
   "icon": "wave"
  },
  "changed": {
   "words": "changed since it was recorded",
   "mark": "ready",
   "icon": "stale"
  },
  "in_take": {
   "words": "said in the take",
   "mark": "done",
   "icon": "take"
  },
  "not_recorded": {
   "words": "not recorded yet",
   "mark": "none"
  }
 },
 "cast": {
  "has_picture": {
   "words": "has a picture",
   "mark": "done"
  },
  "no_picture": {
   "words": "no picture yet",
   "mark": "none"
  }
 },
 "location": {
  "has_picture": {
   "words": "has a picture",
   "mark": "done"
  },
  "no_picture": {
   "words": "no picture yet",
   "mark": "none"
  }
 },
 "prop": {
  "has_picture": {
   "words": "has a picture",
   "mark": "done"
  },
  "no_picture": {
   "words": "no picture yet",
   "mark": "none"
  }
 },
 "library": {
  "to_choose": {
   "words": "waits for your choice",
   "mark": "you"
  },
  "not_made": {
   "words": "not made yet",
   "mark": "none"
  },
  "missing": {
   "words": "file missing",
   "mark": "failed"
  },
  "in_use": {
   "words": "in use",
   "mark": "done"
  },
  "not_in_use": {
   "words": "not in use",
   "mark": "off"
  }
 },
 "style": {
  "in_use": {
   "words": "in use",
   "mark": "done"
  },
  "not_in_use": {
   "words": "not in use",
   "mark": "off"
  }
 },
 "look": {
  "in_use": {
   "words": "in use",
   "mark": "done"
  },
  "not_in_use": {
   "words": "not in use",
   "mark": "off"
  }
 },
 "audio": {
  "in_cut": {
   "words": "in the cut",
   "mark": "done"
  },
  "muted": {
   "words": "muted",
   "mark": "off"
  }
 },
 "lock": {
  "in_use": {
   "words": "in use",
   "mark": "done"
  },
  "not_in_use": {
   "words": "not in use",
   "mark": "off"
  }
 }
};
export const LINKS = {
 "story": {
  "film": "Written from",
  "script": "Became"
 },
 "script": {
  "story": "Written from",
  "scene": "Became"
 },
 "song": {
  "film": "Heard in"
 },
 "scene": {
  "script": "Written from",
  "shot": "Made of",
  "job": "Filmed by",
  "take": "Plays",
  "audio": "Sounds",
  "cut": "Plays in"
 },
 "shot": {
  "scene": "Belongs to",
  "beat": "Shows",
  "job": "Filmed by",
  "take": "Seen in"
 },
 "job": {
  "scene": "Belongs to",
  "shot": "Films",
  "cast": "Shows",
  "job": "Rehearsal of",
  "take": "Rehearsed in"
 },
 "take": {
  "job": "Version of",
  "shot": "Shows",
  "library": "Was sent",
  "cut": "Plays in"
 },
 "cast": {
  "shot": "Seen in",
  "job": "Filmed by",
  "take": "Made into",
  "style": "Drawn in",
  "world": "Belongs to"
 },
 "library": {
  "cast": "Shows",
  "job": "Sent by"
 },
 "cut": {
  "film": "Belongs to"
 },
 "voice": {
  "cast": "Voice of",
  "line": "Speaks"
 },
 "recording": {
  "line": "Cut into"
 },
 "audio": {
  "line": "Comes from",
  "song": "Comes from"
 }
};
export const PAGES = {
 "film": "Bar Sheet",
 "idea": "Idea",
 "script": "Script",
 "storyboard": "Storyboard",
 "assets": "Assets",
 "blockout": "3D Blockout",
 "shoot": "Shoot",
 "cut": "Cut"
};
export const PAGE_STEP = {
 "blockout": "assets"
};
export const MODES = [
 {
  "key": "film",
  "label": "Film",
  "pages": [
   "film",
   "idea",
   "script",
   "assets"
  ]
 },
 {
  "key": "scene",
  "label": "Scene",
  "pages": [
   "storyboard",
   "blockout",
   "shoot",
   "cut"
  ]
 }
];
export const PAGE_IN_MODE = {
 "shoot": "Takes"
};
export const WAS_STEP = {
 "shots": "shoot",
 "pick": "shoot"
};
export const RUNG_STEP = {
 "story": "idea",
 "song": "idea",
 "script": "script",
 "beats": "storyboard",
 "plan": "storyboard",
 "stills": "storyboard",
 "board": "storyboard",
 "previs": "assets",
 "blockout": "assets",
 "refs": "assets",
 "paint": "assets",
 "prompt": "shoot",
 "draft": "shoot",
 "final": "shoot",
 "take": "shoot",
 "finish": "cut"
};
export const KIND_STEP = {
 "story": "idea",
 "song": "idea",
 "script": "script",
 "line": "script",
 "scene": "storyboard",
 "beat": "storyboard",
 "shot": "storyboard",
 "cast": "assets",
 "location": "assets",
 "prop": "assets",
 "guise": "assets",
 "voice": "assets",
 "recording": "assets",
 "model": "assets",
 "library": "assets",
 "ref": "assets",
 "look": "assets",
 "style": "assets",
 "lock": "assets",
 "job": "shoot",
 "take": "shoot",
 "cut": "cut",
 "piece": "cut",
 "timeline": "cut",
 "audio": "cut"
};
export const STEP_STATES = {
 "done": {
  "words": "done",
  "icon": "check"
 },
 "current": {
  "words": "what comes next is here",
  "icon": null
 },
 "open": {
  "words": "something is still missing",
  "icon": null
 },
 "skipped": {
  "words": "none yet",
  "icon": null
 },
 "ahead": {
  "words": "",
  "icon": null
 }
};
export const ACTS = {
 "open": {
  "words": "Open",
  "icon": "read"
 },
 "watch": {
  "words": "Watch",
  "icon": "take"
 },
 "start": {
  "words": "Start",
  "icon": "start"
 },
 "use": {
  "words": "Use This",
  "icon": "use"
 },
 "aside": {
  "words": "Set Aside",
  "icon": "aside"
 },
 "finish": {
  "words": "Finish Film",
  "icon": "finish"
 },
 "reopen": {
  "words": "Reopen Film",
  "icon": "film"
 },
 "write": {
  "words": "Edit",
  "icon": "edit"
 },
 "write_ai": {
  "words": "Write with {ai}",
  "icon": "claude"
 },
 "new": {
  "words": "New",
  "icon": "add"
 },
 "add": {
  "words": "Add",
  "icon": "add"
 },
 "upload": {
  "words": "Upload",
  "icon": "upload"
 },
 "by_hand": {
  "words": "Make by Hand",
  "icon": "model"
 },
 "fetch": {
  "words": "Fetch",
  "icon": "inbox"
 },
 "copy": {
  "words": "Make a Copy",
  "icon": "copy"
 },
 "move_earlier": {
  "words": "Move Earlier",
  "icon": "earlier"
 },
 "move_later": {
  "words": "Move Later",
  "icon": "later"
 },
 "leave_out": {
  "words": "Leave Out",
  "icon": "strike"
 },
 "put_back": {
  "words": "Put Back",
  "icon": "backup"
 },
 "again": {
  "words": "Use It Again",
  "icon": "copy"
 },
 "choose_take": {
  "words": "Choose Version",
  "icon": "take"
 },
 "cut_line": {
  "words": "Cut Line",
  "icon": "cut"
 },
 "start_here": {
  "words": "Start It Here",
  "icon": "startHere"
 },
 "end_here": {
  "words": "End It Here",
  "icon": "endHere"
 },
 "lock": {
  "words": "Lock",
  "icon": "lock"
 },
 "unlock": {
  "words": "Unlock",
  "icon": "lock"
 },
 "ask": {
  "words": "Ask {ai}",
  "icon": "chat"
 },
 "ask_ai": {
  "words": "Ask AI",
  "icon": "chat"
 },
 "check": {
  "words": "Check with {ai}",
  "icon": "touches"
 },
 "check_gemini": {
  "words": "Check with Gemini",
  "icon": "find"
 },
 "describe": {
  "words": "Describe Picture",
  "icon": "picture"
 },
 "update": {
  "words": "Update",
  "icon": "refresh"
 },
 "price": {
  "words": "Get Price",
  "icon": "money"
 },
 "budget": {
  "words": "Set Budget",
  "icon": "money"
 },
 "queue": {
  "words": "Queue",
  "icon": "queue"
 },
 "stop": {
  "words": "Stop",
  "icon": "stop"
 },
 "compare": {
  "words": "Compare",
  "icon": "compare"
 },
 "note": {
  "words": "Write Note",
  "icon": "note"
 },
 "remind": {
  "words": "Remind Me",
  "icon": "flag"
 },
 "undo": {
  "words": "Undo",
  "icon": "revert"
 },
 "history": {
  "words": "See History",
  "icon": "history"
 },
 "settings": {
  "words": "See Settings",
  "icon": "settings"
 },
 "export": {
  "words": "Export",
  "icon": "download"
 },
 "clear": {
  "words": "Clear Text",
  "icon": "clear"
 },
 "accept": {
  "words": "Accept",
  "icon": "check"
 },
 "dismiss": {
  "words": "Dismiss",
  "icon": "reject"
 },
 "save": {
  "words": "Save",
  "icon": "check"
 },
 "cancel": {
  "words": "Cancel",
  "icon": "reject"
 },
 "refresh": {
  "words": "Refresh",
  "icon": "refresh"
 },
 "copy_text": {
  "words": "Copy Text",
  "icon": "copy"
 },
 "send": {
  "words": "Send",
  "icon": "send"
 },
 "look_up": {
  "words": "Look Things Up Online",
  "icon": "world"
 },
 "show_chat": {
  "words": "Show Chat",
  "icon": "panel"
 },
 "hide_chat": {
  "words": "Hide Chat",
  "icon": "panel"
 },
 "more": {
  "words": "More",
  "icon": "more"
 },
 "play": {
  "words": "Play",
  "icon": "start"
 },
 "rehearse": {
  "words": "Rehearse It",
  "icon": "start"
 },
 "pause": {
  "words": "Pause",
  "icon": "pause"
 },
 "to_start": {
  "words": "Back to Start",
  "icon": "toStart"
 },
 "frame_back": {
  "words": "Frame Back",
  "icon": "back"
 },
 "frame_forward": {
  "words": "Frame Forward",
  "icon": "forward"
 },
 "loop": {
  "words": "Loop",
  "icon": "loop"
 },
 "mute": {
  "words": "Mute",
  "icon": "mute"
 },
 "unmute": {
  "words": "Unmute",
  "icon": "speaker"
 },
 "zoom_in": {
  "words": "Zoom In",
  "icon": "zoomIn"
 },
 "zoom_out": {
  "words": "Zoom Out",
  "icon": "zoomOut"
 },
 "zoom_fit": {
  "words": "Fit Scene",
  "icon": "fit"
 },
 "add_take": {
  "words": "Add New Take",
  "icon": "add"
 },
 "update_take": {
  "words": "Update Take",
  "icon": "check"
 },
 "generate": {
  "words": "Generate Video",
  "icon": "start"
 },
 "part_again": {
  "words": "Make This Part Again",
  "icon": "start"
 },
 "mark_final": {
  "words": "Mark Final",
  "icon": "finish"
 },
 "back_to_draft": {
  "words": "Back to Draft",
  "icon": "revert"
 },
 "archive_take": {
  "words": "Archive Take",
  "icon": "inbox"
 },
 "unarchive_take": {
  "words": "Unarchive Take",
  "icon": "backup"
 },
 "delete_take": {
  "words": "Delete Take",
  "icon": "remove"
 },
 "show_archived": {
  "words": "Show Archived Takes",
  "icon": "inbox"
 },
 "hide_archived": {
  "words": "Hide Archived Takes",
  "icon": "inbox"
 },
 "restore_version": {
  "words": "Restore This Version",
  "icon": "backup"
 },
 "download_workflow": {
  "words": "Download Workflow",
  "icon": "download"
 },
 "attach": {
  "words": "Attach",
  "icon": "add"
 },
 "detach": {
  "words": "Remove",
  "icon": "remove"
 },
 "replace_song": {
  "words": "Replace Song",
  "icon": "upload"
 },
 "add_shot": {
  "words": "Add New Shot",
  "icon": "add"
 },
 "update_shot": {
  "words": "Update Shot",
  "icon": "check"
 },
 "delete_shot": {
  "words": "Delete Shot",
  "icon": "remove"
 },
 "add_scene": {
  "words": "Add New Scene",
  "icon": "add"
 },
 "update_scene": {
  "words": "Update Scene",
  "icon": "check"
 },
 "park_scene": {
  "words": "Park Scene",
  "icon": "inbox"
 },
 "unpark_scene": {
  "words": "Put Back in the Film",
  "icon": "backup"
 },
 "delete_scene": {
  "words": "Delete Scene",
  "icon": "remove"
 },
 "add_beat": {
  "words": "Add New Beat",
  "icon": "add"
 },
 "update_beat": {
  "words": "Update Beat",
  "icon": "check"
 },
 "delete_beat": {
  "words": "Delete Beat",
  "icon": "remove"
 },
 "generate_picture": {
  "words": "Generate Picture",
  "icon": "picture"
 },
 "attach_picture": {
  "words": "Attach Picture",
  "icon": "add"
 },
 "remove_picture": {
  "words": "Remove Picture",
  "icon": "remove"
 },
 "add_character": {
  "words": "Add New Character",
  "icon": "add"
 },
 "update_character": {
  "words": "Update Character",
  "icon": "check"
 },
 "delete_character": {
  "words": "Delete Character",
  "icon": "remove"
 },
 "add_place": {
  "words": "Add New Place",
  "icon": "add"
 },
 "update_place": {
  "words": "Update Place",
  "icon": "check"
 },
 "delete_place": {
  "words": "Delete Place",
  "icon": "remove"
 },
 "add_prop": {
  "words": "Add New Prop",
  "icon": "add"
 },
 "update_prop": {
  "words": "Update Prop",
  "icon": "check"
 },
 "delete_prop": {
  "words": "Delete Prop",
  "icon": "remove"
 },
 "add_look": {
  "words": "Add New Look",
  "icon": "add"
 },
 "update_look": {
  "words": "Update Look",
  "icon": "check"
 },
 "delete_look": {
  "words": "Delete Look",
  "icon": "remove"
 },
 "add_picture": {
  "words": "Add New Picture",
  "icon": "add"
 },
 "update_picture": {
  "words": "Update Picture",
  "icon": "check"
 },
 "delete_picture": {
  "words": "Delete Picture",
  "icon": "remove"
 },
 "add_style": {
  "words": "Add New Style",
  "icon": "add"
 },
 "update_style": {
  "words": "Update Style",
  "icon": "check"
 },
 "delete_style": {
  "words": "Delete Style",
  "icon": "remove"
 },
 "add_recipe": {
  "words": "Add New Recipe",
  "icon": "add"
 },
 "update_recipe": {
  "words": "Update Recipe",
  "icon": "check"
 },
 "delete_recipe": {
  "words": "Delete Recipe",
  "icon": "remove"
 },
 "add_fixed_words": {
  "words": "Add New Fixed Words",
  "icon": "add"
 },
 "update_fixed_words": {
  "words": "Update Fixed Words",
  "icon": "check"
 },
 "delete_fixed_words": {
  "words": "Delete Fixed Words",
  "icon": "remove"
 },
 "add_recording": {
  "words": "Add New Recording",
  "icon": "add"
 },
 "update_recording": {
  "words": "Update Recording",
  "icon": "check"
 },
 "delete_recording": {
  "words": "Delete Recording",
  "icon": "remove"
 },
 "add_model": {
  "words": "Add New 3D Model",
  "icon": "add"
 },
 "update_model": {
  "words": "Update 3D Model",
  "icon": "check"
 },
 "delete_model": {
  "words": "Delete 3D Model",
  "icon": "remove"
 },
 "add_line": {
  "words": "Add New Line",
  "icon": "add"
 },
 "update_line": {
  "words": "Update Line",
  "icon": "check"
 },
 "delete_line": {
  "words": "Delete Line",
  "icon": "remove"
 },
 "add_sound": {
  "words": "Add New Sound",
  "icon": "add"
 },
 "update_sound": {
  "words": "Update Sound",
  "icon": "check"
 },
 "delete_sound": {
  "words": "Delete Sound",
  "icon": "remove"
 },
 "add_cut": {
  "words": "Add New Cut",
  "icon": "add"
 },
 "update_cut": {
  "words": "Update Cut",
  "icon": "check"
 },
 "delete_cut": {
  "words": "Delete Cut",
  "icon": "remove"
 },
 "add_film": {
  "words": "Add New Film",
  "icon": "add"
 },
 "update_film": {
  "words": "Update Film",
  "icon": "check"
 },
 "delete_film": {
  "words": "Delete Film",
  "icon": "remove"
 },
 "add_world": {
  "words": "Add New World",
  "icon": "add"
 },
 "update_world": {
  "words": "Update World",
  "icon": "check"
 },
 "update_voice": {
  "words": "Update Voice",
  "icon": "check"
 },
 "choose_voice": {
  "words": "Choose Voice",
  "icon": "voice"
 },
 "update_idea": {
  "words": "Update Idea",
  "icon": "check"
 },
 "update_script": {
  "words": "Update Script",
  "icon": "check"
 },
 "update_song": {
  "words": "Update Song Brief",
  "icon": "check"
 },
 "use_version": {
  "words": "Use This Version",
  "icon": "use"
 },
 "protect_version": {
  "words": "Protect This Version",
  "icon": "lock"
 },
 "unprotect_version": {
  "words": "Take Protection Off",
  "icon": "lock"
 },
 "take_out": {
  "words": "Take It Out",
  "icon": "strike"
 },
 "delete_version": {
  "words": "Delete This Version",
  "icon": "remove"
 },
 "save_film": {
  "words": "Save Film",
  "icon": "film"
 },
 "draft_idea": {
  "words": "Draft Idea",
  "icon": "claude"
 },
 "draft_script": {
  "words": "Draft Script",
  "icon": "claude"
 },
 "script_from_scenes": {
  "words": "Write Script from Scenes",
  "icon": "claude"
 },
 "beats_from_shots": {
  "words": "Write Beats from Shots",
  "icon": "claude"
 },
 "start_from_clip": {
  "words": "Start from a Clip",
  "icon": "upload"
 },
 "save_version": {
  "words": "Save as New Version",
  "icon": "add"
 },
 "speak_lines": {
  "words": "Speak These Lines",
  "icon": "start"
 },
 "trim_sound": {
  "words": "Trim",
  "icon": "cut"
 },
 "put_on_cut": {
  "words": "Put on the Cut",
  "icon": "cut"
 },
 "send_sound": {
  "words": "Send with the Takes",
  "icon": "take"
 },
 "delete_older": {
  "words": "Delete Older Versions",
  "icon": "remove"
 },
 "wipe_versions": {
  "words": "Wipe All Versions",
  "icon": "clear"
 },
 "draft_next": {
  "words": "Draft Next Step",
  "icon": "claude"
 },
 "write_up_to_shots": {
  "words": "Write up to the Shots",
  "icon": "claude"
 },
 "build_rest": {
  "words": "Build the Rest",
  "icon": "claude"
 },
 "make_variant": {
  "words": "Make Variant",
  "icon": "copy"
 },
 "save_archive": {
  "words": "Save Archive",
  "icon": "download"
 },
 "save_edit_list": {
  "words": "Save Edit List",
  "icon": "download"
 },
 "note_moment": {
  "words": "Write Note Here",
  "icon": "note"
 },
 "open_take": {
  "words": "Open Take",
  "icon": "read"
 },
 "open_3d": {
  "words": "Open in 3D",
  "icon": "blockout"
 },
 "export_blockout": {
  "words": "Export Blockout",
  "icon": "download"
 },
 "guide_take": {
  "words": "Attach to a Take",
  "icon": "add"
 },
 "follow_clip": {
  "words": "Follow a Clip",
  "icon": "upload"
 },
 "make_track": {
  "words": "Make Track",
  "icon": "start"
 },
 "frames_from_clip": {
  "words": "Frames from the Clip",
  "icon": "upload"
 },
 "pull_frame": {
  "words": "Pull Frame",
  "icon": "picture"
 },
 "pull_frames": {
  "words": "Pull One for Each Shot",
  "icon": "picture"
 },
 "new_take_from": {
  "words": "New Take from This One",
  "icon": "copy"
 },
 "from_clip": {
  "words": "Lay Out from a Clip",
  "icon": "upload"
 },
 "start_from_video": {
  "words": "Start from a Video",
  "icon": "upload"
 },
 "add_from_video": {
  "words": "Add Scenes from a Video",
  "icon": "upload"
 },
 "create_scenes": {
  "words": "Create Scenes and Shots",
  "icon": "add"
 },
 "go_on": {
  "words": "Go On",
  "icon": "onward"
 },
 "scene_begins": {
  "words": "New Scene from Here",
  "icon": "add"
 },
 "same_scene": {
  "words": "Same Scene as Before",
  "icon": "up"
 },
 "join_shot": {
  "words": "Join with the Shot Before",
  "icon": "up"
 },
 "join_shots": {
  "words": "Join Them",
  "icon": "up"
 },
 "take_in": {
  "words": "Take In Again",
  "icon": "add"
 },
 "beside_clip": {
  "words": "Side by Side",
  "icon": "compare"
 },
 "delete_note": {
  "words": "Delete Note",
  "icon": "remove"
 },
 "do_notes": {
  "words": "Do These Notes",
  "icon": "claude"
 },
 "lay_out": {
  "words": "Lay Out",
  "icon": "blockout"
 },
 "use_times": {
  "words": "Use These Times",
  "icon": "check"
 },
 "read_stills": {
  "words": "Read the Stills",
  "icon": "claude"
 },
 "open_version": {
  "words": "Open Version",
  "icon": "read"
 },
 "open_storyboard": {
  "words": "Open Storyboard",
  "icon": "read"
 },
 "back_to_scene": {
  "words": "Back to the Scene",
  "icon": "read"
 },
 "back_to_film": {
  "words": "Back to the Film",
  "icon": "read"
 },
 "open_assets": {
  "words": "Open Assets",
  "icon": "read"
 },
 "add_session": {
  "words": "Add Session Notes",
  "icon": "add"
 },
 "open_idea": {
  "words": "Open Idea",
  "icon": "read"
 },
 "place_by_hand": {
  "words": "Place in This Scene",
  "icon": "edit"
 },
 "back_to_plan": {
  "words": "Back to the Plan",
  "icon": "backup"
 },
 "generate_all": {
  "words": "Generate All Pictures",
  "icon": "picture"
 },
 "generate_four": {
  "words": "Generate 4 Pictures",
  "icon": "picture"
 },
 "generate_another": {
  "words": "Generate Another Like This",
  "icon": "copy"
 },
 "nine_fields": {
  "words": "Edit As Nine Fields",
  "icon": "edit"
 },
 "same_recipe": {
  "words": "Use Its Recipe Again",
  "icon": "look"
 },
 "save_recipe": {
  "words": "Save Its Recipe",
  "icon": "look"
 },
 "use_as_picture": {
  "words": "Use As The Picture",
  "icon": "use"
 },
 "only_style": {
  "words": "Keep Only The Art Style",
  "icon": "style"
 },
 "idea_from_clip": {
  "words": "Start An Idea From It",
  "icon": "idea"
 },
 "build_prompt": {
  "words": "Build Prompt",
  "icon": "claude"
 },
 "queue_take": {
  "words": "Queue Take",
  "icon": "queue"
 },
 "start_queue": {
  "words": "Start Queue",
  "icon": "start"
 },
 "pause_queue": {
  "words": "Pause Queue",
  "icon": "pause"
 },
 "replace_results": {
  "words": "Replace Results",
  "icon": "use"
 },
 "remove_from_queue": {
  "words": "Remove from Queue",
  "icon": "remove"
 },
 "use_as": {
  "words": "Use As",
  "icon": "use"
 },
 "add_to_library": {
  "words": "Add to Library",
  "icon": "add"
 },
 "clear_list": {
  "words": "Clear This List",
  "icon": "clear"
 },
 "make_version": {
  "words": "Make New Version",
  "icon": "copy"
 },
 "choose_redo": {
  "words": "Choose What to Redo",
  "icon": "check"
 },
 "done": {
  "words": "Done",
  "icon": "check"
 },
 "is_this_one": {
  "words": "It Is This One",
  "icon": "use"
 },
 "sort_names": {
  "words": "Sort Them",
  "icon": "claude"
 },
 "plan_pictures": {
  "words": "Plan Its Pictures",
  "icon": "claude"
 },
 "propose_designs": {
  "words": "Propose Six Designs",
  "icon": "claude"
 },
 "merge_designs": {
  "words": "Merge the Designs I Like",
  "icon": "claude"
 },
 "list_needs": {
  "words": "List What the Film Needs",
  "icon": "claude"
 },
 "play_all": {
  "words": "Play All",
  "icon": "start"
 },
 "play_part": {
  "words": "Play the Stretch",
  "icon": "start"
 },
 "remove": {
  "words": "Remove",
  "icon": "remove"
 }
};
export const FIELDS = {
 "world": {
  "title": {
   "label": "Title"
  },
  "background": {
   "label": "Background",
   "help": "What {ai} should know before writing"
  },
  "budget": {
   "label": "Budget",
   "help": "The most it may cost, in dollars"
  },
  "aspect": {
   "label": "Aspect ratio",
   "help": "What a new film starts with"
  },
  "fps": {
   "label": "Frames per second",
   "help": "What a new film starts with"
  },
  "length": {
   "label": "Length",
   "help": "What a new film starts with, in seconds"
  },
  "bpm": {
   "label": "Tempo",
   "help": "What a new film starts with, in beats per minute"
  },
  "meter": {
   "label": "Metre",
   "help": "What a new film starts with"
  },
  "video": {
   "label": "Video model"
  },
  "platform": {
   "label": "Made for",
   "help": "Where it will be shown"
  },
  "stills": {
   "label": "Picture model"
  },
  "previs": {
   "label": "Pre-vis route"
  },
  "folder": {
   "label": "Folder"
  },
  "bin_days": {
   "label": "Keep removed for",
   "help": "Days before a removed thing is gone"
  },
  "campaign_file": {
   "label": "Campaign file"
  }
 },
 "film": {
  "title": {
   "label": "Title"
  },
  "about": {
   "label": "About",
   "help": "In a sentence or two"
  },
  "aspect": {
   "label": "Aspect ratio",
   "help": "Its frame: width to height, such as 16:9 or 9:16"
  },
  "fps": {
   "label": "Frames per second"
  },
  "length": {
   "label": "Length",
   "help": "In seconds"
  },
  "bpm": {
   "label": "Tempo",
   "help": "Of its song, in beats per minute"
  },
  "meter": {
   "label": "Metre",
   "help": "Of its song, such as 3/4"
  },
  "background": {
   "label": "Background",
   "help": "What {ai} should know before writing"
  },
  "budget": {
   "label": "Budget",
   "help": "The most it may cost, in dollars"
  },
  "arrivals": {
   "label": "Gemini checks",
   "help": "Every new version is sent to Google and checked"
  },
  "review_arrivals": {
   "label": "Gemini checks",
   "help": "Every new version is sent to Google and checked"
  },
  "order": {
   "label": "Order"
  },
  "style": {
   "label": "Style"
  }
 },
 "scene": {
  "name": {
   "label": "Name"
  },
  "purpose": {
   "label": "Purpose",
   "help": "What the audience gets from it"
  },
  "value": {
   "label": "How it turns",
   "help": "How it opens, and how it closes"
  },
  "driver": {
   "label": "Conflict",
   "help": "Who wants what, and what stands against it"
  },
  "tone": {
   "label": "Tone"
  },
  "blocking": {
   "label": "Blocking",
   "help": "Who stands and moves where"
  },
  "light": {
   "label": "Light",
   "help": "Where it comes from, its colour, and how it changes"
  },
  "sound": {
   "label": "Sound",
   "help": "What is heard, in order, without the spoken lines"
  },
  "details": {
   "label": "Must be seen",
   "help": "What holds in every shot of the scene"
  },
  "location": {
   "label": "Place",
   "help": "Where it happens, for each shot that has no place of its own"
  },
  "order": {
   "label": "Order"
  },
  "film": {
   "label": "Film"
  },
  "track": {
   "label": "Preparation",
   "help": "Quick, or full with pre-vis and blockout"
  },
  "motion": {
   "label": "Motion source"
  },
  "motion_note": {
   "label": "Motion note"
  },
  "time": {
   "label": "Time of day"
  },
  "time_why": {
   "label": "Reason"
  },
  "new_day": {
   "label": "New day",
   "help": "It starts a new day"
  },
  "scene_props": {
   "label": "Loose props",
   "help": "Nobody carries them"
  },
  "scene_props_why": {
   "label": "Reason"
  },
  "wardrobe": {
   "label": "Wardrobe"
  },
  "wardrobe_why": {
   "label": "Reason"
  },
  "props": {
   "label": "Carried props"
  },
  "props_why": {
   "label": "Reason"
  },
  "injuries": {
   "label": "Injuries"
  },
  "injuries_why": {
   "label": "Reason"
  }
 },
 "beat": {
  "text": {
   "label": "Fact",
   "help": "The one thing the audience learns"
  },
  "added": {
   "label": "Added",
   "help": "{ai} put it in; the script does not say it"
  },
  "shots": {
   "label": "Shots"
  }
 },
 "shot": {
  "name": {
   "label": "Name"
  },
  "size": {
   "label": "Shot size"
  },
  "lens": {
   "label": "Lens",
   "help": "In mm"
  },
  "height": {
   "label": "Camera height"
  },
  "angle": {
   "label": "Camera angle"
  },
  "move": {
   "label": "Camera move"
  },
  "staging": {
   "label": "Camera position"
  },
  "location": {
   "label": "Place"
  },
  "cast": {
   "label": "Characters"
  },
  "props": {
   "label": "Props"
  },
  "action": {
   "label": "Action",
   "help": "What happens, and how it is played"
  },
  "want": {
   "label": "Want",
   "help": "What they are after in this moment"
  },
  "turn": {
   "label": "What changes",
   "help": "The instant it shifts, and what shows it"
  },
  "reaction": {
   "label": "Reaction",
   "help": "Who takes it in, and what their face does"
  },
  "pause": {
   "label": "Pause",
   "help": "A stillness on purpose: where, and how many seconds"
  },
  "windup": {
   "label": "Wind-up",
   "help": "How far it pulls back, how long it holds, how fast it lets go"
  },
  "impact": {
   "label": "Impact",
   "help": "What takes over the picture when the blow lands: when, its shape, its colours"
  },
  "details": {
   "label": "Must be seen",
   "help": "What has to be right in the picture, such as which hand holds what"
  },
  "intent": {
   "label": "Why this framing",
   "help": "Why the camera sees it this way"
  },
  "why": {
   "label": "Why this shot",
   "help": "Why the film needs this shot"
  },
  "cut_out": {
   "label": "Ends on",
   "help": "What the cut away from it lands on"
  },
  "range_s": {
   "label": "Time in scene"
  },
  "range": {
   "label": "Time in scene",
   "help": "In seconds, from and to"
  },
  "length": {
   "label": "Length",
   "help": "In seconds"
  },
  "beats": {
   "label": "Beats",
   "help": "Their numbers, like 3, 4"
  },
  "beat": {
   "label": "Beat"
  },
  "keyframe": {
   "label": "Keyframe",
   "help": "A picture of it can start or end a take"
  },
  "notes": {
   "label": "Notes"
  }
 },
 "job": {
  "name": {
   "label": "Name"
  },
  "target": {
   "label": "Model"
  },
  "duration_s": {
   "label": "Length",
   "help": "In seconds"
  },
  "duration": {
   "label": "Length",
   "help": "In seconds"
  },
  "quality": {
   "label": "Quality"
  },
  "h3_final": {
   "label": "Quality",
   "help": "Quick, or full"
  },
  "aspect": {
   "label": "Aspect ratio"
  },
  "h3_size": {
   "label": "Pixel size"
  },
  "sound": {
   "label": "Take sound",
   "help": "The model's own, or silent"
  },
  "h3_mode": {
   "label": "Mode"
  },
  "steps": {
   "label": "Steps",
   "help": "More is slower and finer"
  },
  "h3_seed": {
   "label": "Seed",
   "help": "The same number gives the same chances"
  },
  "h3_loras": {
   "label": "LoRAs",
   "help": "Small add-ons that change the look or the motion"
  },
  "shots": {
   "label": "Shots"
  },
  "grade": {
   "label": "Draft or final"
  },
  "guide": {
   "label": "Guide video"
  },
  "video": {
   "label": "Guide video"
  },
  "context_from": {
   "label": "Continues from",
   "help": "The take goes on from the last frames of that version"
  },
  "continuity": {
   "label": "Joins on"
  },
  "frames_per_segment": {
   "label": "Frames per part"
  },
  "refs": {
   "label": "Attached",
   "help": "In the order the prompt names them"
  },
  "pictures": {
   "label": "Attached",
   "help": "In the order the prompt names them"
  },
  "images": {
   "label": "Extra pictures"
  },
  "audio": {
   "label": "Extra sounds"
  },
  "route": {
   "label": "Provider"
  },
  "budget": {
   "label": "Budget",
   "help": "The most it may cost, in dollars"
  },
  "prompt": {
   "label": "Prompt"
  },
  "locks": {
   "label": "Fixed words",
   "help": "Go into every prompt exactly as written"
  }
 },
 "take": {
  "model": {
   "label": "Model"
  },
  "usd": {
   "label": "Cost"
  },
  "date": {
   "label": "Date"
  },
  "wrong": {
   "label": "Problems"
  },
  "route": {
   "label": "Fix in",
   "help": "The page where it is mended"
  },
  "notes": {
   "label": "Notes"
  },
  "prompt": {
   "label": "Prompt"
  },
  "shots": {
   "label": "Shots"
  },
  "pictures": {
   "label": "Attached",
   "help": "In the order the prompt names them"
  }
 },
 "line": {
  "who": {
   "label": "Speaker"
  },
  "text": {
   "label": "Words"
  },
  "voice_id": {
   "label": "Voice",
   "help": "Empty: the character's own"
  },
  "at": {
   "label": "Starts at",
   "help": "Seconds into the scene"
  },
  "note": {
   "label": "Delivery",
   "help": "How it is said"
  },
  "clip": {
   "label": "Recording",
   "help": "Its own sound, sent with the takes that film it"
  },
  "gain": {
   "label": "Volume",
   "help": "In the cut, in dB; 0 is as it was recorded"
  },
  "pos": {
   "label": "Order"
  }
 },
 "cut": {
  "in_use": {
   "label": "Cut in use",
   "help": "The one this page shows and Save Film saves"
  },
  "name": {
   "label": "Name"
  },
  "note": {
   "label": "Note"
  }
 },
 "audio": {
  "label": {
   "label": "Name"
  },
  "kind": {
   "label": "Type"
  },
  "at": {
   "label": "Starts at",
   "help": "Seconds into the scene"
  },
  "in": {
   "label": "Trim start",
   "help": "Seconds left out at its start"
  },
  "end": {
   "label": "Trim end",
   "help": "Seconds left out at its end"
  },
  "gain": {
   "label": "Volume",
   "help": "In dB; 0 is as the file is"
  },
  "fade_in": {
   "label": "Fade in",
   "help": "Seconds it comes in over; 0 for none"
  },
  "fade_out": {
   "label": "Fade out",
   "help": "Seconds it goes out over; 0 for none"
  },
  "mute": {
   "label": "Muted"
  }
 },
 "cast": {
  "name": {
   "label": "Name"
  },
  "about": {
   "label": "About",
   "help": "Face, hair, build, clothes: what an eye sees"
  },
  "height": {
   "label": "Height"
  },
  "colour": {
   "label": "Guide colour",
   "help": "Its block's colour in a guide video"
  },
  "sheet": {
   "label": "Picture"
  },
  "voice": {
   "label": "Voice"
  },
  "voice_name": {
   "label": "ElevenLabs voice"
  },
  "voice_id": {
   "label": "ElevenLabs id"
  },
  "locks": {
   "label": "Fixed words",
   "help": "Go into every prompt exactly as written"
  },
  "lora": {
   "label": "LoRAs",
   "help": "Small add-ons that change the look or the motion"
  },
  "real": {
   "label": "Real source",
   "help": "The real game or world it belongs to"
  },
  "real_refs": {
   "label": "Source pictures"
  }
 },
 "location": {
  "name": {
   "label": "Name"
  },
  "about": {
   "label": "About",
   "help": "What an eye sees there"
  },
  "plate": {
   "label": "Picture"
  },
  "locks": {
   "label": "Fixed words",
   "help": "Go into every prompt exactly as written"
  },
  "real": {
   "label": "Real source",
   "help": "The real game or world it belongs to"
  },
  "real_refs": {
   "label": "Source pictures"
  }
 },
 "prop": {
  "name": {
   "label": "Name"
  },
  "about": {
   "label": "About",
   "help": "Shape, size, material, colour: what an eye sees"
  },
  "picture": {
   "label": "Picture"
  },
  "locks": {
   "label": "Fixed words",
   "help": "Go into every prompt exactly as written"
  },
  "real": {
   "label": "Real source",
   "help": "The real game or world it belongs to"
  },
  "real_refs": {
   "label": "Source pictures"
  }
 },
 "voice": {
  "voice_name": {
   "label": "ElevenLabs voice"
  },
  "voice_id": {
   "label": "ElevenLabs id"
  },
  "voice": {
   "label": "Voice clip",
   "help": "A short recording that shows how it sounds"
  },
  "locks": {
   "label": "Fixed words",
   "help": "Go into every prompt exactly as written"
  }
 },
 "library": {
  "name": {
   "label": "Name"
  },
  "about": {
   "label": "About",
   "help": "What it shows"
  },
  "tags": {
   "label": "Tags"
  },
  "kind": {
   "label": "Type"
  },
  "cast": {
   "label": "Characters"
  },
  "locations": {
   "label": "Places"
  },
  "props": {
   "label": "Props"
  },
  "scenes": {
   "label": "Scenes"
  },
  "route": {
   "label": "Model"
  },
  "prompt": {
   "label": "Prompt"
  },
  "size": {
   "label": "Size"
  },
  "aspect": {
   "label": "Shape"
  },
  "look": {
   "label": "Recipe",
   "help": "The settings it is made with on this PC"
  },
  "style": {
   "label": "Style",
   "help": "The art style added to its prompt"
  },
  "surface": {
   "label": "Made on"
  },
  "uses": {
   "label": "Tries",
   "help": "How many it took"
  },
  "change": {
   "label": "Changes",
   "help": "Only what is to differ"
  },
  "real": {
   "label": "Real source",
   "help": "The real game or world it belongs to"
  },
  "real_refs": {
   "label": "Source pictures"
  }
 },
 "style": {
  "title": {
   "label": "Name"
  },
  "words": {
   "label": "Words"
  },
  "note": {
   "label": "Inspiration",
   "help": "Where it comes from"
  },
  "refs": {
   "label": "Example pictures"
  }
 },
 "lock": {
  "title": {
   "label": "Name"
  },
  "text": {
   "label": "Words"
  },
  "kind": {
   "label": "Type"
  },
  "owner": {
   "label": "Belongs to",
   "help": "A voice or behaviour: a character. Light: a place. A lens: nobody"
  }
 },
 "flag": {
  "text": {
   "label": "Reminder",
   "help": "What is wrong or worth a look"
  },
  "cause": {
   "label": "Cause"
  }
 },
 "text": {
  "version": {
   "label": "Version"
  },
  "written": {
   "label": "Date"
  },
  "why": {
   "label": "Reason"
  },
  "words": {
   "label": "Words"
  }
 },
 "guise": {
  "name": {
   "label": "Name"
  },
  "about": {
   "label": "What differs",
   "help": "From how they are described"
  },
  "picture": {
   "label": "Picture"
  }
 },
 "look": {
  "title": {
   "label": "Name"
  },
  "build": {
   "label": "Model"
  },
  "loras": {
   "label": "LoRAs",
   "help": "Small add-ons that change the look or the motion"
  },
  "size": {
   "label": "Pixel size"
  },
  "steps": {
   "label": "Steps",
   "help": "More is slower and finer"
  },
  "cfg": {
   "label": "CFG",
   "help": "How strictly it follows the prompt"
  },
  "sampler": {
   "label": "Sampler"
  },
  "scheduler": {
   "label": "Scheduler"
  },
  "shift": {
   "label": "Shift"
  },
  "negative": {
   "label": "Negative prompt"
  }
 }
};
